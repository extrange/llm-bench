from __future__ import annotations

import asyncio
import json
import math
import secrets
import shutil
import time
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Iterator

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from . import models
from .benchmark_seed import CANONICAL_SUITE_NAME, get_current_suite
from .atlas import MockAtlas, extract_max_context
from .events import add_event, fetch_events, serialize_event
from .evidence import coverage_for_tasks, reusable_trials, run_reuse_preview, suite_tasks
from .hf_inspect import HFInspectError, inspect_hf_repo
from .measurement import DEFAULT_PROFILE_SETTINGS
from .providers import list_providers, provider_logo_path, provider_public, resolve_provider
from .ranking import fit_bradley_terry, outcome_to_score, pareto_frontier
from .recipe_schema import schema_for_engine, validate_recipe

router = APIRouter(prefix="/api/v1")


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.sessionmaker()
    try:
        yield session
    finally:
        session.close()


Db = Annotated[Session, Depends(get_db)]


# ---------------------------------------------------------------------------
# serializers


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _rater(request: Request, db: Session) -> models.User:
    rid = request.session.get("rater_id")
    if rid:
        found = db.get(models.User, rid)
        if found is not None:
            return found
    rater = models.User(
        username=f"rater-{secrets.token_hex(6)}",
        password_hash="",
        role="rater",
    )
    db.add(rater)
    db.commit()
    db.refresh(rater)
    request.session["rater_id"] = rater.id
    return rater


def measurement_dict(m: models.RecipeMeasurement | None) -> dict[str, Any] | None:
    if m is None:
        return None
    raw = m.raw or {}
    request = raw.get("request") if isinstance(raw, dict) else {}
    request = request if isinstance(request, dict) else {}
    decode_info = request.get("decode") if isinstance(request.get("decode"), dict) else {}
    prefill_info = request.get("prefill") if isinstance(request.get("prefill"), dict) else {}
    return {
        "id": m.id,
        "recipe_id": m.recipe_id,
        "kind": m.kind,
        "label": m.label,
        "configured_max_context": m.configured_max_context,
        "tested": m.tested,
        "baseline_vram_mb": m.baseline_vram_mb,
        "peak_vram_mb": m.peak_vram_mb,
        "host_ram_peak_mb": m.host_ram_peak_mb,
        "prefill_tps": m.prefill_tps,
        "decode_tps": m.decode_tps,
        "decode_tokens": decode_info.get("decode_tokens"),
        "max_decode_tokens": decode_info.get("max_tokens_requested"),
        "prefill_tokens": prefill_info.get("prompt_n"),
        "load_time_s": m.load_time_s,
        "notes": m.notes,
        "raw": m.raw,
        "created_at": _iso(m.created_at),
    }


def recipe_model_dict(r: models.Recipe) -> dict[str, Any]:
    provider = resolve_provider(r.family, r.name)
    return {
        "family": r.family,
        "format": r.format,
        "quant": r.quant,
        "source_url": r.source_url,
        "source_revision": r.source_revision,
        "file_path": r.file_path,
        "file_hash": r.file_hash,
        "file_size_bytes": r.file_size_bytes,
        "params_total_b": r.params_total_b,
        "params_active_b": r.params_active_b,
        "bpw": r.bpw,
        "notes": r.notes,
        "provider": provider_public(provider) if provider else None,
    }


def recipe_summary(r: models.Recipe) -> dict[str, Any]:
    return {
        "id": r.id,
        "name": r.name,
        "label": r.name,
        "engine": r.engine,
        "description": r.description,
        "reasoning_effort": r.reasoning_effort or "max",
        "model": recipe_model_dict(r),
        "max_context": extract_max_context(r.engine, r.payload or {}),
        "created_at": _iso(r.created_at),
    }


def recipe_detail(r: models.Recipe) -> dict[str, Any]:
    return {**recipe_summary(r), "payload": r.payload or {}}


def task_dict(
    t: models.Task,
    *,
    include_config: bool = False,
    include_prompt: bool = True,
    coverage: dict[str, int] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id,
        "task_key": t.task_key,
        "revision": t.revision,
        "slug": t.slug,
        "name": t.name or t.slug,
        "runner_type": t.runner_type or "agentic",
        "created_at": _iso(t.created_at),
        "config_keys": sorted((t.config or {}).keys()),
    }
    if include_prompt:
        out["prompt"] = t.prompt
    if include_config:
        out["config"] = t.config or {}
    if coverage is not None:
        out["coverage"] = coverage
    return out


def suite_summary(s: models.Suite) -> dict[str, Any]:
    task_types: dict[str, int] = {}
    for task in s.tasks:
        key = task.runner_type or "agentic"
        task_types[key] = task_types.get(key, 0) + 1
    return {
        "id": s.id,
        "name": s.name,
        "version": s.version,
        "version_label": s.version_label,
        "label": s.label,
        "is_current": s.is_current,
        "archived": s.archived,
        "runner_type": s.runner_type,
        "description": s.description,
        "task_count": len(s.tasks),
        "task_types": task_types,
        "created_at": _iso(s.created_at),
    }


def suite_detail(s: models.Suite, db: Session | None = None) -> dict[str, Any]:
    tasks = s.tasks
    coverage = coverage_for_tasks(db, [t.id for t in tasks]) if db is not None else {}
    return {
        **suite_summary(s),
        "manifest": s.manifest or {},
        "tasks": [
            task_dict(
                t,
                include_config=(t.runner_type or "agentic") != "arc",
                coverage=coverage.get(t.id),
            )
            for t in tasks
        ],
    }


def submission_dict(sub: models.Submission | None) -> dict[str, Any] | None:
    if sub is None:
        return None
    shots = (sub.manifest or {}).get("screenshots") or {}
    return {
        "id": sub.id,
        "token": sub.tenant_key,
        "entry_path": sub.entry_path,
        "artifact_url": f"/artifacts/{sub.tenant_key}/{sub.entry_path}",
        "screenshots": [
            {"name": name, "url": f"/screenshots/{sub.tenant_key}/{name}"}
            for name in (shots.get("files") or [])
        ],
        "manifest": sub.manifest or {},
        "created_at": _iso(sub.created_at),
    }


def trial_dict(
    t: models.Trial,
    *,
    reused: bool = False,
    reused_from_run_id: int | None = None,
) -> dict[str, Any]:
    return {
        "id": t.id,
        "run_id": t.run_id,
        "reused": reused,
        "reused_from_run_id": reused_from_run_id,
        "task": task_dict(t.task, include_config=False) if t.task else None,
        "attempt_index": t.attempt_index,
        "status": t.status,
        "started_at": _iso(t.started_at),
        "completed_at": _iso(t.completed_at),
        "duration_s": t.duration_s,
        "error": t.error,
        "tokens": t.tokens or {},
        "objective_score": t.objective_score,
        "objective_details": t.objective_details or {},
        "metrics": t.metrics or {},
        "harbor_job": t.harbor_job,
        "submission": submission_dict(t.submission),
    }


def _trial_counts(db: Session, run_ids: list[int]) -> dict[int, dict[str, int]]:
    if not run_ids:
        return {}
    rows = db.execute(
        select(models.Trial.run_id, models.Trial.status, func.count(models.Trial.id))
        .where(models.Trial.run_id.in_(run_ids))
        .group_by(models.Trial.run_id, models.Trial.status)
    ).all()
    out: dict[int, dict[str, int]] = defaultdict(dict)
    for run_id, status, count in rows:
        out[run_id][status] = int(count)
    return out


TERMINAL_TRIAL_STATUSES = {"completed", "failed"}


def _run_progress(
    r: models.Run,
    trial_rows: list[tuple[int, str]],
    reused_task_ids: list[int] | None = None,
) -> dict[str, int]:
    suite = r.suite
    task_ids = [t.id for t in suite.tasks] if suite else []
    total_tasks = len(task_ids)
    trials_per_task = max(1, int(r.trials_per_task or 1))
    by_task: dict[int, list[str]] = defaultdict(list)
    for task_id, status in trial_rows:
        by_task[task_id].append(status)
    reused_by_task: dict[int, int] = defaultdict(int)
    for task_id in reused_task_ids or []:
        reused_by_task[task_id] += 1
    finished_tasks = 0
    for task_id in task_ids:
        statuses = by_task.get(task_id, [])
        terminal = sum(1 for status in statuses if status in TERMINAL_TRIAL_STATUSES)
        if terminal + reused_by_task.get(task_id, 0) >= trials_per_task:
            finished_tasks += 1
    status_counts = Counter(status for _task_id, status in trial_rows)
    reused_total = len(reused_task_ids or [])
    terminal_trials = sum(status_counts[s] for s in TERMINAL_TRIAL_STATUSES) + reused_total
    total_trials = total_tasks * trials_per_task
    return {
        "total_tasks": total_tasks,
        "finished_tasks": finished_tasks,
        "remaining_tasks": max(0, total_tasks - finished_tasks),
        "total_trials": total_trials,
        "completed_trials": status_counts["completed"] + reused_total,
        "failed_trials": status_counts["failed"],
        "terminal_trials": terminal_trials,
        "running_trials": status_counts["running"],
        "pending_trials": status_counts["pending"],
        "queued_trials": max(0, total_trials - len(trial_rows) - reused_total),
        "reused_trials": reused_total,
    }


def _run_progress_map(db: Session, runs: list[models.Run]) -> dict[int, dict[str, int]]:
    if not runs:
        return {}
    run_ids = [r.id for r in runs]
    rows = db.execute(
        select(models.Trial.run_id, models.Trial.task_id, models.Trial.status).where(
            models.Trial.run_id.in_(run_ids)
        )
    ).all()
    by_run: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for run_id, task_id, status in rows:
        by_run[run_id].append((task_id, status))
    reused_rows = db.execute(
        select(models.RunReusedTrial.run_id, models.Trial.task_id)
        .join(models.Trial, models.Trial.id == models.RunReusedTrial.trial_id)
        .where(models.RunReusedTrial.run_id.in_(run_ids))
    ).all()
    reused_by_run: dict[int, list[int]] = defaultdict(list)
    for run_id, task_id in reused_rows:
        reused_by_run[int(run_id)].append(int(task_id))
    return {
        r.id: _run_progress(r, by_run.get(r.id, []), reused_by_run.get(r.id, []))
        for r in runs
    }


def run_summary(
    r: models.Run,
    counts: dict[str, int] | None = None,
    progress: dict[str, int] | None = None,
) -> dict[str, Any]:
    return {
        "id": r.id,
        "recipe_id": r.recipe_id,
        "suite_id": r.suite_id,
        "recipe": recipe_summary(r.recipe) if r.recipe else None,
        "suite": suite_summary(r.suite) if r.suite else None,
        "harness_version": r.harness_version,
        "trials_per_task": r.trials_per_task,
        "reuse_existing": bool(r.reuse_existing),
        "status": r.status,
        "error": r.error,
        "settings": r.settings or {},
        "atlas_applied": (r.atlas_state or {}).get("applied") if r.atlas_state else None,
        "trial_counts": counts or {},
        "progress": progress if progress is not None else _run_progress(r, []),
        "created_at": _iso(r.created_at),
        "started_at": _iso(r.started_at),
        "completed_at": _iso(r.completed_at),
    }


def job_dict(j: models.MeasurementJob) -> dict[str, Any]:
    return {
        "id": j.id,
        "recipe_id": j.recipe_id,
        "recipe": recipe_summary(j.recipe) if j.recipe else None,
        "status": j.status,
        "kind": j.kind,
        "label": j.label,
        "settings": j.settings or {},
        "error": j.error,
        "created_at": _iso(j.created_at),
        "started_at": _iso(j.started_at),
        "completed_at": _iso(j.completed_at),
    }


def _latest_measurements(db: Session) -> dict[tuple[int, str], models.RecipeMeasurement]:
    rows = db.scalars(
        select(models.RecipeMeasurement).order_by(models.RecipeMeasurement.id.desc())
    )
    out: dict[tuple[int, str], models.RecipeMeasurement] = {}
    for row in rows:
        out.setdefault((row.recipe_id, row.kind), row)
    return out


# ---------------------------------------------------------------------------
# events / atlas


def _serialize_event_row(row: models.Event) -> dict[str, Any]:
    return serialize_event(row)


@router.get("/events")
async def events_stream(
    request: Request,
    after_id: int = 0,
    run_id: int | None = None,
    include_model: bool = False,
):
    header_last = request.headers.get("last-event-id")
    if header_last and header_last.isdigit():
        after_id = max(after_id, int(header_last))
    factory = request.app.state.sessionmaker

    async def generator():
        last_id = after_id
        last_heartbeat = time.monotonic()

        def read_batch(cursor: int) -> tuple[list[dict[str, Any]], int]:
            emitted: list[dict[str, Any]] = []
            with factory() as session:
                for _ in range(4):
                    chunk = fetch_events(session, after_id=cursor, run_id=run_id, limit=500)
                    if not chunk:
                        break
                    cursor = chunk[-1].id
                    for row in chunk:
                        if row.source == "model" and not include_model:
                            continue
                        emitted.append(_serialize_event_row(row))
            return emitted, cursor

        while True:
            if await request.is_disconnected():
                break
            batch, new_cursor = await asyncio.to_thread(read_batch, last_id)
            if batch:
                for item in batch:
                    yield f"id: {item['id']}\ndata: {json.dumps(item)}\n\n"
            last_id = max(last_id, new_cursor)
            now = time.monotonic()
            if now - last_heartbeat > 15:
                last_heartbeat = now
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.35)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/internal/model-events/{token}")
async def ingest_model_events(token: str, request: Request, db: Db):
    body = await request.json()
    events = body.get("events") if isinstance(body, dict) else None
    if not isinstance(events, list):
        raise HTTPException(400, "events list required")
    token_row = db.scalar(
        select(models.TrialIngestToken).where(models.TrialIngestToken.token == token)
    )
    if token_row is None:
        raise HTTPException(404, "unknown ingest token")
    trial = db.get(models.Trial, token_row.trial_id)
    if trial is None:
        raise HTTPException(404, "trial missing")
    added = 0
    for item in events[:2000]:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "model.event")
        data = item.get("data") if isinstance(item.get("data"), dict) else {}
        text = item.get("text")
        if isinstance(text, str) and text:
            data = {**data, "text": text[:20000]}
        add_event(
            db,
            source="model",
            kind=kind,
            run_id=trial.run_id,
            trial_id=trial.id,
            request_id=str(item.get("request_id")) if item.get("request_id") else None,
            data=data,
        )
        added += 1
    db.commit()
    return {"ok": True, "count": added}


def _atlas_status(request: Request) -> dict[str, Any]:
    settings = request.app.state.settings
    cache = getattr(request.app.state, "atlas_cache", None)
    if cache and time.monotonic() - cache[0] < 2.0:
        return cache[1]
    if settings.atlas_mode == "mock":
        result = MockAtlas().status()
    elif not settings.atlas_url:
        result = {"ok": False, "error": "LLM_BENCH_ATLAS_URL not configured"}
    else:
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(
                    f"{settings.atlas_url}/status",
                    headers={"Authorization": f"Bearer {settings.atlas_token}"},
                )
                resp.raise_for_status()
                result = resp.json()
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc)[:300]}
    request.app.state.atlas_cache = (time.monotonic(), result)
    return result


@router.get("/atlas/status")
def atlas_status(request: Request):
    return _atlas_status(request)


@router.get("/dashboard")
def dashboard(request: Request, db: Db):
    run_total = db.scalar(select(func.count(models.Run.id))) or 0
    status_rows = db.execute(select(models.Run.status, func.count(models.Run.id)).group_by(models.Run.status)).all()
    run_status = {status: int(count) for status, count in status_rows}
    active = db.scalars(
        select(models.Run).where(models.Run.status.in_(["queued", "running"])).order_by(models.Run.id.desc()).limit(20)
    ).all()
    counts = _trial_counts(db, [r.id for r in active])
    active_progress = _run_progress_map(db, active)
    recent = db.scalars(select(models.Run).order_by(models.Run.id.desc()).limit(8)).all()
    recent_counts = _trial_counts(db, [r.id for r in recent])
    recent_progress = _run_progress_map(db, recent)
    measuring = db.scalars(
        select(models.MeasurementJob).where(models.MeasurementJob.status.in_(["queued", "running"])).order_by(models.MeasurementJob.id.desc()).limit(10)
    ).all()
    return {
        "counts": {
            "recipes": db.scalar(select(func.count(models.Recipe.id))) or 0,
            "suites": db.scalar(select(func.count(models.Suite.id)).where(models.Suite.archived.is_(False))) or 0,
            "runs": run_total,
            "submissions": db.scalar(select(func.count(models.Submission.id))) or 0,
            "ratings": db.scalar(select(func.count(models.Rating.id))) or 0,
            "queued_runs": run_status.get("queued", 0),
            "running_runs": run_status.get("running", 0),
        },
        "run_status": run_status,
        "active_runs": [run_summary(r, counts.get(r.id), active_progress.get(r.id)) for r in active],
        "recent_runs": [run_summary(r, recent_counts.get(r.id), recent_progress.get(r.id)) for r in recent],
        "measurement_jobs": [job_dict(j) for j in measuring],
        "atlas": _atlas_status(request),
    }


# ---------------------------------------------------------------------------
# recipes / providers


class ModelIn(BaseModel):
    family: str = ""
    format: str = ""
    quant: str = ""
    source_url: str = ""
    source_revision: str = ""
    file_path: str = ""
    file_hash: str = ""
    file_size_bytes: int | None = None
    params_total_b: float | None = None
    params_active_b: float | None = None
    bpw: float | None = None
    notes: str = ""


class RecipeCreate(BaseModel):
    name: str
    engine: str
    description: str = ""
    payload: dict[str, Any]
    model: ModelIn = Field(default_factory=ModelIn)


class RecipeUpdate(BaseModel):
    name: str | None = None
    description: str | None = None


class RecipeValidateIn(BaseModel):
    engine: str
    payload: dict[str, Any]


class InspectRecipeIn(BaseModel):
    url: str


@router.get("/model-providers")
def model_providers():
    return {"providers": list_providers()}


@router.get("/model-providers/{provider_id}/logo.svg")
def model_provider_logo(provider_id: str):
    path = provider_logo_path(provider_id)
    if path is None:
        raise HTTPException(404, "provider logo not found")
    return Response(
        content=path.read_text(encoding="utf-8"),
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/recipes/schema")
def recipe_schema(engine: str = "llama_cpp"):
    try:
        return schema_for_engine(engine)
    except KeyError:
        raise HTTPException(404, "unknown engine")


@router.post("/recipes/inspect")
def inspect_recipe(body: InspectRecipeIn, request: Request):
    token = getattr(request.app.state.settings, "hf_token", "")
    try:
        return inspect_hf_repo(body.url, token=token)
    except HFInspectError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Hugging Face metadata fetch failed: {str(exc)[:300]}")


@router.post("/recipes/validate")
def validate_recipe_endpoint(body: RecipeValidateIn):
    return validate_recipe(body.engine, body.payload)


@router.get("/recipes")
def list_recipes(db: Db):
    recipes = db.scalars(select(models.Recipe).order_by(models.Recipe.name)).all()
    latest = _latest_measurements(db)
    return {
        "recipes": [
            {
                **recipe_summary(r),
                "measurements": {
                    "max_context": measurement_dict(latest.get((r.id, "max_context"))),
                    "profile": measurement_dict(latest.get((r.id, "profile"))),
                },
            }
            for r in recipes
        ]
    }


@router.get("/recipes/{recipe_id}")
def get_recipe(recipe_id: int, db: Db):
    recipe = db.get(models.Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "recipe not found")
    measurements = db.scalars(
        select(models.RecipeMeasurement)
        .where(models.RecipeMeasurement.recipe_id == recipe.id)
        .order_by(models.RecipeMeasurement.id.desc())
    ).all()
    jobs = db.scalars(
        select(models.MeasurementJob)
        .where(models.MeasurementJob.recipe_id == recipe.id)
        .order_by(models.MeasurementJob.id.desc())
        .limit(30)
    ).all()
    runs = db.scalars(
        select(models.Run).where(models.Run.recipe_id == recipe.id).order_by(models.Run.id.desc()).limit(30)
    ).all()
    counts = _trial_counts(db, [r.id for r in runs])
    progress = _run_progress_map(db, runs)
    return {
        "recipe": recipe_detail(recipe),
        "measurements": [measurement_dict(m) for m in measurements],
        "jobs": [job_dict(j) for j in jobs],
        "runs": [run_summary(r, counts.get(r.id), progress.get(r.id)) for r in runs],
    }


def _apply_model_fields(recipe: models.Recipe, model: ModelIn) -> None:
    recipe.family = model.family.strip()
    recipe.format = model.format.strip()
    recipe.quant = model.quant.strip()
    recipe.source_url = model.source_url.strip()
    recipe.source_revision = model.source_revision.strip()
    recipe.file_path = model.file_path.strip()
    recipe.file_hash = model.file_hash.strip()
    recipe.file_size_bytes = model.file_size_bytes
    recipe.params_total_b = model.params_total_b
    recipe.params_active_b = model.params_active_b
    recipe.bpw = model.bpw
    recipe.notes = model.notes.strip()


@router.post("/recipes")
def create_recipe(body: RecipeCreate, db: Db):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "recipe name is required")
    if db.scalar(select(models.Recipe).where(models.Recipe.name == name)):
        raise HTTPException(409, "a recipe with this name already exists")
    validation = validate_recipe(body.engine, body.payload)
    if not validation["valid"]:
        raise HTTPException(422, validation)
    recipe = models.Recipe(
        name=name,
        engine=body.engine,
        payload=body.payload,
        description=body.description.strip(),
        reasoning_effort="max",
    )
    _apply_model_fields(recipe, body.model)
    db.add(recipe)
    db.flush()
    add_event(db, source="system", kind="recipe.created", data={"recipe_id": recipe.id, "name": recipe.name})
    db.commit()
    db.refresh(recipe)
    return recipe_detail(recipe)


@router.patch("/recipes/{recipe_id}")
def update_recipe(recipe_id: int, body: RecipeUpdate, db: Db):
    recipe = db.get(models.Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "recipe not found")
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "recipe name is required")
        other = db.scalar(
            select(models.Recipe).where(models.Recipe.name == name, models.Recipe.id != recipe.id)
        )
        if other:
            raise HTTPException(409, "a recipe with this name already exists")
        recipe.name = name
    if body.description is not None:
        recipe.description = body.description.strip()
    add_event(db, source="system", kind="recipe.updated", data={"recipe_id": recipe.id, "name": recipe.name})
    db.commit()
    db.refresh(recipe)
    return recipe_detail(recipe)


@router.delete("/recipes/{recipe_id}")
def delete_recipe(recipe_id: int, request: Request, db: Db):
    recipe = db.get(models.Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "recipe not found")
    runs = db.scalars(select(models.Run).where(models.Run.recipe_id == recipe.id)).all()
    if any(run.status in {"queued", "running"} for run in runs):
        raise HTTPException(409, "recipe has active runs; wait until they finish before deleting")
    settings = request.app.state.settings
    for run in runs:
        _delete_run_records(db, run, settings)
    db.execute(delete(models.RecipeMeasurement).where(models.RecipeMeasurement.recipe_id == recipe.id))
    db.execute(delete(models.MeasurementJob).where(models.MeasurementJob.recipe_id == recipe.id))
    db.delete(recipe)
    db.commit()
    return {"ok": True, "id": recipe_id, "runs_deleted": len(runs)}


class MeasureCreate(BaseModel):
    kind: str = "max_context"
    label: str = ""
    settings: dict[str, Any] = Field(default_factory=dict)


@router.post("/recipes/{recipe_id}/measure")
def create_measurement(recipe_id: int, body: MeasureCreate, request: Request, db: Db):
    recipe = db.get(models.Recipe, recipe_id)
    if recipe is None:
        raise HTTPException(404, "recipe not found")
    kind = body.kind if body.kind in {"max_context", "profile"} else "max_context"
    label = body.label.strip() or ("max-context" if kind == "max_context" else "profile")
    settings_obj = dict(body.settings or {})
    if kind == "profile" and not settings_obj:
        settings_obj = dict(DEFAULT_PROFILE_SETTINGS)
    rater = _rater(request, db)
    job = models.MeasurementJob(
        recipe_id=recipe.id,
        kind=kind,
        label=label,
        settings=settings_obj,
        status="queued",
        created_by=rater.id,
    )
    db.add(job)
    db.flush()
    add_event(db, source="system", kind="measurement.status", data={"job_id": job.id, "recipe_id": recipe.id, "status": "queued", "kind": kind})
    db.commit()
    return job_dict(job)


# ---------------------------------------------------------------------------
# suites / tasks


class TaskDraft(BaseModel):
    task_id: int | None = None
    based_on_task_id: int | None = None
    slug: str = ""
    name: str = ""
    prompt: str = ""
    runner_type: str = ""
    config: dict[str, Any] | None = None


class SuiteCreate(BaseModel):
    description: str = ""
    manifest: dict[str, Any] = Field(default_factory=dict)
    tasks: list[TaskDraft]


VALID_RUNNERS = {"arc", "agentic", "simulated"}


def _slugify(value: str) -> str:
    import re

    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug[:64].rstrip("-") or "task"


def _auto_task_name(prompt: str) -> str:
    for line in prompt.splitlines():
        line = line.strip()
        if line:
            return line[:80].rstrip()
    return "Untitled task"


def _unique_task_key(db: Session, base: str) -> str:
    key = base[:160].rstrip("-") or "task"
    suffix = 2
    while db.scalar(select(models.Task.id).where(models.Task.task_key == key)) is not None:
        tail = f"-{suffix}"
        key = f"{base[: 160 - len(tail)].rstrip('-')}{tail}"
        suffix += 1
    return key


def _resolve_runner(value: str, fallback: str = "agentic") -> str:
    runner = (value or "").strip() or fallback
    if runner not in VALID_RUNNERS:
        raise HTTPException(400, "runner_type must be arc, agentic, or simulated")
    return runner


@router.get("/tasks")
def list_tasks(db: Db, q: str = "", runner_type: str = ""):
    rows = db.scalars(
        select(models.Task).order_by(models.Task.task_key, models.Task.revision.desc())
    ).all()
    latest: dict[str, models.Task] = {}
    for task in rows:
        latest.setdefault(task.task_key, task)
    tasks = list(latest.values())
    if runner_type:
        tasks = [t for t in tasks if (t.runner_type or "agentic") == runner_type]
    needle = q.strip().lower()
    if needle:
        tasks = [
            t
            for t in tasks
            if needle in (t.name or "").lower()
            or needle in t.slug.lower()
            or needle in t.task_key.lower()
            or needle in (t.prompt or "").lower()
        ]
    coverage = coverage_for_tasks(db, [t.id for t in tasks])
    tasks.sort(key=lambda t: ((t.runner_type or "agentic"), (t.name or t.slug).lower()))
    return {
        "tasks": [
            task_dict(t, include_config=False, include_prompt=True, coverage=coverage.get(t.id))
            for t in tasks
        ]
    }


@router.get("/suites")
def list_suites(db: Db):
    suites = db.scalars(
        select(models.Suite)
        .where(
            models.Suite.name == CANONICAL_SUITE_NAME,
            models.Suite.version_label != "",
            models.Suite.archived.is_(False),
        )
        .order_by(models.Suite.version.desc())
    ).all()
    return {"suites": [suite_summary(s) for s in suites]}


@router.get("/suites/{suite_id}")
def get_suite(suite_id: int, db: Db):
    suite = db.get(models.Suite, suite_id)
    if suite is None:
        raise HTTPException(404, "suite not found")
    return suite_detail(suite, db)


@router.post("/suites")
def create_suite(body: SuiteCreate, db: Db):
    if not body.tasks:
        raise HTTPException(400, "a suite version requires at least one task")
    latest = db.scalar(
        select(func.max(models.Suite.version)).where(
            models.Suite.name == CANONICAL_SUITE_NAME
        )
    ) or 0
    new_version = int(latest) + 1
    label = f"v0.{new_version}"
    for existing in db.scalars(
        select(models.Suite).where(
            models.Suite.name == CANONICAL_SUITE_NAME,
            models.Suite.is_current.is_(True),
        )
    ).all():
        existing.is_current = False

    selected: list[models.Task] = []
    seen_keys: set[str] = set()
    for draft in body.tasks:
        if draft.task_id is not None and draft.based_on_task_id is not None:
            raise HTTPException(400, "provide either task_id or based_on_task_id, not both")
        if draft.task_id is not None:
            task = db.get(models.Task, draft.task_id)
            if task is None:
                raise HTTPException(404, f"task {draft.task_id} not found")
            if task.task_key in seen_keys:
                raise HTTPException(400, "a task can only appear once in a suite version")
            seen_keys.add(task.task_key)
            selected.append(task)
            continue
        if draft.based_on_task_id is not None:
            base = db.get(models.Task, draft.based_on_task_id)
            if base is None:
                raise HTTPException(404, f"task {draft.based_on_task_id} not found")
            if base.task_key in seen_keys:
                raise HTTPException(400, "a task can only appear once in a suite version")
            prompt = (draft.prompt or "").strip() or base.prompt
            if not prompt:
                raise HTTPException(400, "task prompt is required")
            name = (draft.name or "").strip() or base.name or _auto_task_name(prompt)
            slug = (draft.slug or "").strip() or base.slug
            runner = _resolve_runner(draft.runner_type, base.runner_type or "agentic")
            config = base.config if draft.config is None else draft.config
            next_revision = (
                db.scalar(
                    select(func.max(models.Task.revision)).where(
                        models.Task.task_key == base.task_key
                    )
                )
                or base.revision
            ) + 1
            task = models.Task(
                task_key=base.task_key,
                revision=int(next_revision),
                slug=slug,
                name=name,
                prompt=prompt,
                runner_type=runner,
                config=config or {},
            )
            db.add(task)
            db.flush()
            seen_keys.add(task.task_key)
            selected.append(task)
            continue

        prompt = draft.prompt.strip()
        if not prompt:
            raise HTTPException(400, "task prompt is required")
        requested_slug = draft.slug.strip()
        if requested_slug:
            key = _slugify(requested_slug)
            if db.scalar(select(models.Task.id).where(models.Task.task_key == key)) is not None:
                raise HTTPException(409, "a task with this slug already exists")
        else:
            key = _unique_task_key(db, _slugify(draft.name.strip() or prompt))
        runner = _resolve_runner(draft.runner_type)
        task = models.Task(
            task_key=key,
            revision=1,
            slug=key,
            name=draft.name.strip() or _auto_task_name(prompt),
            prompt=prompt,
            runner_type=runner,
            config=draft.config or {},
        )
        db.add(task)
        db.flush()
        seen_keys.add(task.task_key)
        selected.append(task)

    runner_types = {(t.runner_type or "agentic") for t in selected}
    runner_type = next(iter(runner_types)) if len(runner_types) == 1 else "mixed"
    suite = models.Suite(
        name=CANONICAL_SUITE_NAME,
        version=new_version,
        version_label=label,
        is_current=True,
        archived=False,
        runner_type=runner_type,
        description=body.description.strip(),
        manifest=body.manifest,
    )
    db.add(suite)
    db.flush()
    for position, task in enumerate(selected):
        db.add(models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position))
    add_event(
        db,
        source="system",
        kind="suite.created",
        data={"suite_id": suite.id, "label": suite.label},
    )
    db.commit()
    db.refresh(suite)
    return suite_detail(suite, db)


# ---------------------------------------------------------------------------
# runs


class RunCreate(BaseModel):
    recipe_id: int
    suite_id: int | None = None
    trials_per_task: int = 3
    harness_version: str = "harbor-pi-v1"
    settings: dict[str, Any] = Field(default_factory=dict)
    reuse_existing: bool = True


@router.get("/runs")
def list_runs(
    db: Db,
    status: str | None = None,
    suite_id: int | None = None,
    recipe_id: int | None = None,
    limit: int = 100,
):
    limit = max(1, min(limit, 500))
    stmt = select(models.Run).order_by(models.Run.id.desc()).limit(limit)
    if status:
        stmt = stmt.where(models.Run.status == status)
    if suite_id:
        stmt = stmt.where(models.Run.suite_id == suite_id)
    if recipe_id:
        stmt = stmt.where(models.Run.recipe_id == recipe_id)
    runs = db.scalars(stmt).all()
    counts = _trial_counts(db, [r.id for r in runs])
    progress = _run_progress_map(db, runs)
    return {"runs": [run_summary(r, counts.get(r.id), progress.get(r.id)) for r in runs]}


@router.get("/runs/preview")
def preview_run(
    db: Db,
    recipe_id: int,
    suite_id: int | None = None,
    trials_per_task: int = 3,
    reuse_existing: bool = True,
):
    recipe = db.get(models.Recipe, recipe_id)
    suite = db.get(models.Suite, suite_id) if suite_id else get_current_suite(db)
    if recipe is None or suite is None:
        raise HTTPException(400, "recipe_id and a valid suite are required")
    if suite.archived:
        raise HTTPException(400, "archived suite version cannot be used for new runs")
    return run_reuse_preview(
        db,
        recipe_id=recipe.id,
        suite_id=suite.id,
        trials_per_task=max(1, min(trials_per_task, 20)),
        reuse_existing=reuse_existing,
    )


@router.post("/runs")
def create_run(body: RunCreate, request: Request, db: Db):
    recipe = db.get(models.Recipe, body.recipe_id)
    suite = db.get(models.Suite, body.suite_id) if body.suite_id else get_current_suite(db)
    if recipe is None or suite is None:
        raise HTTPException(400, "recipe_id and a valid suite are required")
    if suite.archived or suite.name != CANONICAL_SUITE_NAME or not suite.version_label:
        raise HTTPException(400, "runs require a current benchmark suite version")
    rater = _rater(request, db)
    run = models.Run(
        recipe_id=recipe.id,
        suite_id=suite.id,
        harness_version=body.harness_version.strip() or "v1",
        trials_per_task=max(1, min(body.trials_per_task, 20)),
        status="queued",
        settings=body.settings,
        reuse_existing=body.reuse_existing,
        created_by=rater.id,
    )
    db.add(run)
    db.flush()
    add_event(
        db,
        source="system",
        kind="run.status",
        run_id=run.id,
        data={
            "status": "queued",
            "recipe_id": recipe.id,
            "suite_id": suite.id,
            "reuse_existing": body.reuse_existing,
        },
    )
    db.commit()
    db.refresh(run)
    return run_summary(run, {}, _run_progress_map(db, [run]).get(run.id))


@router.get("/runs/{run_id}")
def get_run(run_id: int, db: Db):
    run = db.get(models.Run, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    trials = list(
        db.scalars(
            select(models.Trial)
            .where(models.Trial.run_id == run.id)
            .order_by(models.Trial.id)
        )
    )
    reused = list(
        db.scalars(
            select(models.Trial)
            .join(models.RunReusedTrial, models.RunReusedTrial.trial_id == models.Trial.id)
            .where(models.RunReusedTrial.run_id == run.id)
            .order_by(models.Trial.id)
        )
    )
    counts = Counter(t.status for t in trials)
    counts["completed"] += len(reused)
    progress = _run_progress(
        run,
        [(t.task_id, t.status) for t in trials],
        [t.task_id for t in reused],
    )
    task_positions = {t.id: idx for idx, t in enumerate(run.suite.tasks)} if run.suite else {}
    entries = [(t, False, None) for t in trials] + [(t, True, t.run_id) for t in reused]
    entries.sort(
        key=lambda item: (
            task_positions.get(item[0].task_id, 999999),
            item[0].attempt_index,
            1 if item[1] else 0,
            item[0].id,
        )
    )
    return {
        "run": {
            **run_summary(run, dict(counts), progress),
            "atlas_state": run.atlas_state or {},
            "recipe_payload": run.recipe.payload if run.recipe else {},
            "suite_manifest": run.suite.manifest if run.suite else {},
        },
        "trials": [
            trial_dict(trial, reused=is_reused, reused_from_run_id=origin)
            for trial, is_reused, origin in entries
        ],
        "last_event_id": db.scalar(select(func.max(models.Event.id))) or 0,
    }


def _delete_run_records(db: Session, run: models.Run, settings: Any) -> None:
    trials = db.scalars(select(models.Trial).where(models.Trial.run_id == run.id)).all()
    trial_ids = [t.id for t in trials]
    submissions = db.scalars(
        select(models.Submission).where(models.Submission.trial_id.in_(trial_ids))
    ).all() if trial_ids else []
    submission_ids = [s.id for s in submissions]
    tokens = [s.tenant_key for s in submissions]
    harbor_jobs = [t.harbor_job for t in trials if t.harbor_job]
    if trial_ids:
        db.execute(
            delete(models.RunReusedTrial).where(
                or_(
                    models.RunReusedTrial.run_id == run.id,
                    models.RunReusedTrial.trial_id.in_(trial_ids),
                )
            )
        )
    else:
        db.execute(delete(models.RunReusedTrial).where(models.RunReusedTrial.run_id == run.id))
    if submission_ids:
        db.execute(
            delete(models.Rating).where(
                or_(
                    models.Rating.left_submission_id.in_(submission_ids),
                    models.Rating.right_submission_id.in_(submission_ids),
                )
            )
        )
    if trial_ids:
        db.execute(delete(models.TrialIngestToken).where(models.TrialIngestToken.trial_id.in_(trial_ids)))
        db.execute(
            delete(models.Event).where(
                or_(models.Event.run_id == run.id, models.Event.trial_id.in_(trial_ids))
            )
        )
    else:
        db.execute(delete(models.Event).where(models.Event.run_id == run.id))
    run_id = run.id
    db.delete(run)
    db.commit()

    for token in tokens:
        shutil.rmtree(settings.submissions_dir / token, ignore_errors=True)
        shutil.rmtree(settings.data_dir / "screenshots" / token, ignore_errors=True)
    shutil.rmtree(settings.runs_dir / f"run-{run_id}", ignore_errors=True)
    for job_name in harbor_jobs:
        if Path(job_name).name != job_name:
            continue
        shutil.rmtree(settings.jobs_dir / job_name, ignore_errors=True)
        for suffix in (".json", ".log"):
            try:
                (settings.harbor_dir / "jobs" / f"{job_name}{suffix}").unlink()
            except FileNotFoundError:
                pass


@router.delete("/runs/{run_id}")
def delete_run(run_id: int, request: Request, db: Db):
    run = db.get(models.Run, run_id)
    if run is None:
        raise HTTPException(404, "run not found")
    if run.status in {"queued", "running"}:
        raise HTTPException(409, "active runs cannot be deleted; wait until the run finishes")
    referenced_by = sorted(
        set(
            db.scalars(
                select(models.RunReusedTrial.run_id)
                .join(models.Trial, models.Trial.id == models.RunReusedTrial.trial_id)
                .where(
                    models.Trial.run_id == run.id,
                    models.RunReusedTrial.run_id != run.id,
                )
            ).all()
        )
    )
    if referenced_by:
        names = ", ".join(f"#{rid}" for rid in referenced_by)
        raise HTTPException(
            409,
            f"run #{run.id} has trials reused by run(s) {names}; delete those runs first",
        )
    _delete_run_records(db, run, request.app.state.settings)
    return {"ok": True, "id": run_id}


@router.get("/runs/{run_id}/model-events")
def get_run_model_events(run_id: int, db: Db, after_id: int = 0, trial_id: int | None = None, limit: int = 5000):
    limit = max(1, min(limit, 20000))
    stmt = (
        select(models.Event)
        .where(models.Event.run_id == run_id, models.Event.source == "model", models.Event.kind.like("model.%"))
        .order_by(models.Event.id)
    )
    if after_id:
        stmt = stmt.where(models.Event.id > after_id).limit(limit)
        rows = list(db.scalars(stmt))
    else:
        stmt = stmt.order_by(models.Event.id.desc()).limit(limit)
        rows = list(reversed(list(db.scalars(stmt))))
    if trial_id is not None:
        rows = [r for r in rows if r.trial_id == trial_id]
    return {"events": [serialize_event(r) for r in rows], "last_id": rows[-1].id if rows else after_id}


# ---------------------------------------------------------------------------
# measurements


@router.get("/measurements")
def list_measurements(db: Db):
    recipes = db.scalars(select(models.Recipe).order_by(models.Recipe.name)).all()
    latest = _latest_measurements(db)
    jobs = db.scalars(select(models.MeasurementJob).order_by(models.MeasurementJob.id.desc()).limit(60)).all()
    return {
        "recipes": [
            {
                **recipe_summary(r),
                "measurements": {
                    "max_context": measurement_dict(latest.get((r.id, "max_context"))),
                    "profile": measurement_dict(latest.get((r.id, "profile"))),
                },
            }
            for r in recipes
        ],
        "jobs": [job_dict(j) for j in jobs],
    }


# ---------------------------------------------------------------------------
# ratings / leaderboard


def _sub_recipe_map(db: Session) -> dict[int, int]:
    return dict(
        db.execute(
            select(models.Submission.id, models.Run.recipe_id)
            .join(models.Trial, models.Submission.trial_id == models.Trial.id)
            .join(models.Run, models.Trial.run_id == models.Run.id)
        ).all()
    )


def _candidate_pair(db: Session, rater_id: int, suite_filter: int | None = None):
    suite_task_ids: set[int] | None = None
    if suite_filter is not None:
        suite_task_ids = set(
            db.scalars(
                select(models.SuiteTask.task_id).where(
                    models.SuiteTask.suite_id == suite_filter
                )
            )
        )
        if not suite_task_ids:
            return None
    rows = db.execute(
        select(models.Submission, models.Trial, models.Run, models.Task)
        .join(models.Trial, models.Submission.trial_id == models.Trial.id)
        .join(models.Run, models.Trial.run_id == models.Run.id)
        .join(models.Task, models.Trial.task_id == models.Task.id)
        .where(models.Trial.status == "completed")
    ).all()
    if suite_task_ids is not None:
        rows = [r for r in rows if r[3].id in suite_task_ids]
    by_task: dict[int, list[Any]] = defaultdict(list)
    for row in rows:
        by_task[row[3].id].append(row)
    rated = db.scalars(select(models.Rating).where(models.Rating.rater_id == rater_id)).all()
    rated_pairs = {frozenset((r.left_submission_id, r.right_submission_id)) for r in rated}
    pair_counts: Counter[tuple[int, int]] = Counter()
    sub_counts: Counter[int] = Counter()
    mapped = _sub_recipe_map(db)
    for r in rated:
        if suite_task_ids is not None and r.task_id not in suite_task_ids:
            continue
        lr = mapped.get(r.left_submission_id)
        rr = mapped.get(r.right_submission_id)
        if lr is None or rr is None:
            continue
        a, b = sorted((lr, rr))
        pair_counts[(a, b)] += 1
        sub_counts[r.left_submission_id] += 1
        sub_counts[r.right_submission_id] += 1
    candidates = []
    for task_id, items in by_task.items():
        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                a_sub, a_trial, a_run, a_task = items[i]
                b_sub, b_trial, b_run, b_task = items[j]
                if a_run.recipe_id == b_run.recipe_id:
                    continue
                if frozenset((a_sub.id, b_sub.id)) in rated_pairs:
                    continue
                lo, hi = sorted((a_run.recipe_id, b_run.recipe_id))
                score = (
                    pair_counts[(lo, hi)],
                    sub_counts[a_sub.id] + sub_counts[b_sub.id],
                )
                candidates.append((score, a_sub, b_sub, a_task, suite_filter))
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    best = candidates[0][0]
    pool = [c for c in candidates if c[0] == best]
    _, a_sub, b_sub, task, suite_id = secrets.choice(pool)
    if secrets.randbelow(2):
        left, right = b_sub, a_sub
    else:
        left, right = a_sub, b_sub
    return left, right, task, suite_id

def _artifact_url(request: Request, sub: models.Submission) -> str:
    base = request.app.state.settings.artifact_base_url.rstrip("/")
    suffix = f"/artifacts/{sub.tenant_key}/{sub.entry_path}"
    return (base + suffix) if base else suffix


def _public_submission(request: Request, sub: models.Submission) -> dict[str, Any]:
    shots = ((sub.manifest or {}).get("screenshots") or {}).get("files") or []
    return {
        "id": sub.id,
        "artifact_url": _artifact_url(request, sub),
        "screenshots": [
            {"name": name, "url": f"/screenshots/{sub.tenant_key}/{name}"}
            for name in shots
        ],
    }


@router.get("/rate/next")
def rate_next(request: Request, db: Db, suite_id: int | None = None):
    rater = _rater(request, db)
    if suite_id is None:
        current = get_current_suite(db)
        suite_id = current.id if current is not None else None
    candidate = _candidate_pair(db, rater.id, suite_id)
    if candidate is None:
        return {"empty": True}
    left, right, task, found_suite_id = candidate
    suite = db.get(models.Suite, found_suite_id)
    return {
        "empty": False,
        "task": {"id": task.id, "slug": task.slug, "name": task.name, "prompt": task.prompt},
        "suite": suite_summary(suite) if suite else None,
        "left": _public_submission(request, left),
        "right": _public_submission(request, right),
        "separate_artifact_origin": bool(request.app.state.settings.artifact_base_url),
    }


class RatingCreate(BaseModel):
    left_submission_id: int
    right_submission_id: int
    outcome: str
    comment: str = ""


@router.post("/ratings")
def create_rating(body: RatingCreate, request: Request, db: Db):
    rater = _rater(request, db)
    if body.outcome not in {"left", "right", "tie", "both_bad"}:
        raise HTTPException(400, "invalid outcome")
    if body.left_submission_id == body.right_submission_id:
        raise HTTPException(400, "submissions must differ")
    left = db.get(models.Submission, body.left_submission_id)
    right = db.get(models.Submission, body.right_submission_id)
    if not left or not right:
        raise HTTPException(404, "submission not found")
    lt = db.get(models.Trial, left.trial_id)
    rt = db.get(models.Trial, right.trial_id)
    if not lt or not rt or lt.task_id != rt.task_id:
        raise HTTPException(400, "submissions must belong to the same task")
    duplicate = db.scalar(
        select(models.Rating).where(
            models.Rating.rater_id == rater.id,
            models.Rating.task_id == lt.task_id,
            (
                ((models.Rating.left_submission_id == left.id) & (models.Rating.right_submission_id == right.id))
                | ((models.Rating.left_submission_id == right.id) & (models.Rating.right_submission_id == left.id))
            ),
        )
    )
    if duplicate is not None:
        raise HTTPException(409, "you already compared that pair")
    rating = models.Rating(
        task_id=lt.task_id,
        left_submission_id=left.id,
        right_submission_id=right.id,
        rater_id=rater.id,
        outcome=body.outcome,
        comment=body.comment.strip()[:4000],
    )
    db.add(rating)
    db.flush()
    add_event(db, source="system", kind="rating.created", data={"rating_id": rating.id, "task_id": lt.task_id})
    db.commit()
    return {"ok": True, "id": rating.id}


def _throughput_for_recipe(
    latest: dict[tuple[int, str], models.RecipeMeasurement], recipe_id: int
) -> dict[str, Any] | None:
    decode_tps = None
    prefill_tps = None
    decode_source = None
    prefill_source = None
    decode_tokens = None
    max_decode_tokens = None
    prefill_tokens = None
    measured_at = None
    for kind in ("profile", "max_context"):
        m = latest.get((recipe_id, kind))
        if m is None:
            continue
        raw = m.raw or {}
        request = raw.get("request") if isinstance(raw, dict) else {}
        request = request if isinstance(request, dict) else {}
        if decode_tps is None and m.decode_tps is not None:
            decode_tps = m.decode_tps
            decode_source = m.kind
            measured_at = measured_at or _iso(m.created_at)
            decode_info = request.get("decode") if isinstance(request.get("decode"), dict) else {}
            decode_tokens = decode_info.get("decode_tokens")
            max_decode_tokens = decode_info.get("max_tokens_requested")
        if prefill_tps is None and m.prefill_tps is not None:
            prefill_tps = m.prefill_tps
            prefill_source = m.kind
            measured_at = measured_at or _iso(m.created_at)
            prefill_info = request.get("prefill") if isinstance(request.get("prefill"), dict) else {}
            prefill_tokens = prefill_info.get("prompt_n")
    if decode_tps is None and prefill_tps is None:
        return None
    return {
        "decode_tps": decode_tps,
        "prefill_tps": prefill_tps,
        "decode_source": decode_source,
        "prefill_source": prefill_source,
        "decode_tokens": decode_tokens,
        "max_decode_tokens": max_decode_tokens,
        "prefill_tokens": prefill_tokens,
        "measured_at": measured_at,
    }


@router.get("/leaderboard")
def leaderboard(db: Db, suite_id: int | None = None):
    suites = db.scalars(
        select(models.Suite)
        .where(
            models.Suite.name == CANONICAL_SUITE_NAME,
            models.Suite.version_label != "",
            models.Suite.archived.is_(False),
        )
        .order_by(models.Suite.version.desc())
    ).all()
    suite = db.get(models.Suite, suite_id) if suite_id else (get_current_suite(db) or (suites[0] if suites else None))
    out: dict[str, Any] = {
        "suites": [suite_summary(s) for s in suites],
        "suite": suite_summary(suite) if suite else None,
        "rankings": [],
        "objective": [],
        "subjective": [],
        "pareto": [],
        "rating_count": 0,
        "objective_tasks_total": 0,
        "subjective_tasks_total": 0,
    }
    if suite is None:
        return out
    latest = _latest_measurements(db)
    tasks = suite.tasks
    task_ids = [t.id for t in tasks]
    arc_task_ids = [t.id for t in tasks if (t.runner_type or "agentic") == "arc"]
    objective_tasks_total = len(arc_task_ids)
    subjective_tasks_total = sum(
        1 for t in tasks if (t.runner_type or "agentic") in {"agentic", "simulated"}
    )
    # Objective evidence is shared across suite versions by task revision.
    obj_rows = []
    if arc_task_ids:
        obj_rows = db.execute(
            select(models.Run.recipe_id, models.Trial.task_id, models.Trial.objective_score)
            .join(models.Trial, models.Trial.run_id == models.Run.id)
            .where(
                models.Trial.task_id.in_(arc_task_ids),
                models.Trial.status == "completed",
                models.Trial.objective_score.isnot(None),
            )
        ).all()
    by_recipe_task: dict[int, dict[int, list[float]]] = defaultdict(lambda: defaultdict(list))
    for rid, tid, score in obj_rows:
        by_recipe_task[rid][tid].append(float(score))
    objective = []
    for rid, recipe_tasks in by_recipe_task.items():
        task_scores = [sum(v) / len(v) for v in recipe_tasks.values() if v]
        n_trials = sum(len(v) for v in recipe_tasks.values())
        mean = sum(task_scores) / len(task_scores) if task_scores else 0.0
        if len(task_scores) > 1:
            var = sum((s - mean) ** 2 for s in task_scores) / (len(task_scores) - 1)
            se = math.sqrt(var / len(task_scores))
        else:
            se = 0.0
        recipe = db.get(models.Recipe, rid)
        if recipe:
            objective.append(
                {
                    "recipe": recipe_summary(recipe),
                    "mean": mean,
                    "se": se,
                    "n_trials": n_trials,
                    "n_tasks": len(task_scores),
                    "total_tasks": objective_tasks_total,
                    "throughput": _throughput_for_recipe(latest, rid),
                }
            )
    objective.sort(key=lambda r: r["mean"], reverse=True)
    # Subjective ratings are tied to shared task revisions.
    sub_recipe = _sub_recipe_map(db)
    ratings = []
    if task_ids:
        ratings = list(
            db.scalars(
                select(models.Rating).where(models.Rating.task_id.in_(task_ids))
            )
        )
    matches = []
    for rating in ratings:
        lr = sub_recipe.get(rating.left_submission_id)
        rr = sub_recipe.get(rating.right_submission_id)
        if lr is None or rr is None:
            continue
        mapped = outcome_to_score(rating.outcome, lr, rr)
        if mapped is not None:
            matches.append((mapped[0], mapped[1], mapped[2]))
    bt = fit_bradley_terry(matches)
    subjective = []
    strengths: dict[int, float] = {}
    for row in bt:
        recipe = db.get(models.Recipe, row["player"])
        if recipe:
            strengths[recipe.id] = 10.0 ** ((float(row["rating"]) - 1500.0) / 400.0)
            subjective.append(
                {
                    "recipe": recipe_summary(recipe),
                    "rating": row["rating"],
                    "se": row["se"],
                    "matches": row["matches"],
                    "wins": row["wins"],
                    "win_probability": None,
                    "throughput": _throughput_for_recipe(latest, recipe.id),
                }
            )
    for entry in subjective:
        rid = entry["recipe"]["id"]
        own = strengths.get(rid)
        opponents = [strength for other_id, strength in strengths.items() if other_id != rid]
        if own and opponents:
            entry["win_probability"] = sum(
                own / (own + opponent) for opponent in opponents
            ) / len(opponents)
    obj_by_recipe = {o["recipe"]["id"]: o for o in objective}
    sub_by_recipe = {s["recipe"]["id"]: s for s in subjective}
    rankings = []
    for rid in sorted(set(obj_by_recipe) | set(sub_by_recipe)):
        recipe = db.get(models.Recipe, rid)
        if recipe is None:
            continue
        obj = obj_by_recipe.get(rid)
        sub = sub_by_recipe.get(rid)
        obj_component = float(obj["mean"]) if obj else None
        sub_component = (
            float(sub["win_probability"])
            if sub is not None and sub.get("win_probability") is not None
            else None
        )
        combined = (
            0.5 * obj_component + 0.5 * sub_component
            if obj_component is not None and sub_component is not None
            else None
        )
        rankings.append(
            {
                "id": rid,
                "recipe": recipe_summary(recipe),
                "combined_score": combined,
                "components": {
                    "objective": obj_component,
                    "subjective": sub_component,
                },
                "categories_available": int(obj is not None) + int(sub is not None),
                "categories_total": 2,
                "objective": obj,
                "subjective": sub,
                "throughput": _throughput_for_recipe(latest, rid),
            }
        )
    rankings.sort(
        key=lambda r: (
            r["combined_score"] is None,
            -(r["combined_score"] or 0.0),
            -(r["components"]["objective"] or 0.0),
            -(r["subjective"]["rating"] if r["subjective"] else 0.0),
            r["recipe"]["name"].lower(),
        )
    )
    all_recipes = db.scalars(select(models.Recipe).order_by(models.Recipe.name)).all()
    if subjective:
        metric_by_recipe = {s["recipe"]["id"]: ("elo", s["rating"], s["se"], s["matches"]) for s in subjective}
    else:
        metric_by_recipe = {o["recipe"]["id"]: ("score", o["mean"], o["se"], o["n_trials"]) for o in objective}
    pareto = []
    for recipe in all_recipes:
        if recipe.id not in metric_by_recipe:
            continue
        qkind, qval, qse, samples = metric_by_recipe[recipe.id]
        m = latest.get((recipe.id, "max_context"))
        x = m.peak_vram_mb if m else None
        pareto.append(
            {
                "id": recipe.id,
                "recipe": recipe_summary(recipe),
                "x": x,
                "y": qval,
                "quality_kind": qkind,
                "quality_se": qse,
                "samples": samples,
                "measurement": measurement_dict(m),
                "max_context": m.configured_max_context if m else None,
                "throughput": _throughput_for_recipe(latest, recipe.id),
                "frontier": False,
            }
        )
    front = pareto_frontier([{"id": p["id"], "x": p["x"], "y": p["y"]} for p in pareto])
    for p in pareto:
        p["frontier"] = p["id"] in front
    out.update(
        {
            "rankings": rankings,
            "objective": objective,
            "subjective": subjective,
            "pareto": pareto,
            "rating_count": len(ratings),
            "objective_tasks_total": objective_tasks_total,
            "subjective_tasks_total": subjective_tasks_total,
        }
    )
    return out
