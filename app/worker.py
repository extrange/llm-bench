from __future__ import annotations

import hashlib
import os
import secrets
import shutil
import signal
import time
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from . import models
from .atlas import Atlas, MockAtlas, build_atlas
from .config import Settings, get_settings
from .db import init_db, make_engine, make_sessionmaker
from .events import EventWriter, add_event
from .evidence import reusable_trials, suite_tasks
from .measurement import DEFAULT_PROFILE_SETTINGS, measure_recipe
from .reasoning import request_fields, resolve_max_effort
from .runners.arc import run_arc_trial
from .runners.harbor import prepare_task_dir, run_harbor_trial
from .runners.simulated import run_simulated_trial
from .screenshots import capture_screenshots


def _safe_copy_tree(src: Path, dst: Path, *, max_bytes: int = 500 * 1024 * 1024) -> dict[str, Any]:
    """Copy a static artifact tree, rejecting symlinks and bounding size."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    total = 0
    files = 0
    for root, dirs, filenames in os.walk(src, followlinks=False):
        root_path = Path(root)
        rel_root = root_path.relative_to(src)
        target_root = dst / rel_root
        target_root.mkdir(parents=True, exist_ok=True)
        # Never follow symlinked directories.
        for d in list(dirs):
            if (root_path / d).is_symlink():
                dirs.remove(d)
        for name in filenames:
            source = root_path / name
            if source.is_symlink() or not source.is_file():
                continue
            size = source.stat().st_size
            total += size
            if total > max_bytes:
                raise ValueError("artifact exceeds size limit")
            dest = target_root / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, dest)
            files += 1
    return {"files": files, "bytes": total}


def _status_peak_vram(status: dict[str, Any]) -> float | None:
    try:
        return float((status.get("gpu") or {}).get("memory_used_mb"))
    except (TypeError, ValueError):
        return None


def _runtime_payload(recipe: models.Recipe) -> dict[str, Any]:
    import copy

    payload = copy.deepcopy(recipe.payload or {})
    if recipe.engine == "basalt":
        models_list = payload.get("models")
        if isinstance(models_list, list):
            for model in models_list:
                if isinstance(model, dict):
                    model.pop("reasoning-effort", None)
    return payload


def _prepare_model(atlas: Atlas, recipe: models.Recipe) -> dict[str, Any]:
    atlas.apply(recipe.id, recipe.engine, _runtime_payload(recipe))
    return atlas.wait_ready(timeout_s=300.0)


def store_submission(
    session: Session, settings: Settings, trial: models.Trial, artifact_dir: Path, manifest: dict[str, Any]
) -> models.Submission:
    token = secrets.token_urlsafe(12)
    dest = settings.submissions_dir / token
    stats = _safe_copy_tree(artifact_dir, dest)
    entry = "index.html"
    if not (dest / entry).exists():
        candidates = sorted(dest.rglob("index.html"))
        if not candidates:
            shutil.rmtree(dest, ignore_errors=True)
            raise ValueError("artifact has no index.html")
        entry = str(candidates[0].relative_to(dest))
    manifest = {**manifest, "copy": stats, "entry": entry}
    submission = models.Submission(
        trial_id=trial.id,
        tenant_key=token,
        entry_path=entry,
        manifest=manifest,
    )
    session.add(submission)
    session.flush()
    if settings.capture_screenshots:
        shots = capture_screenshots(settings, token, entry)
        submission.manifest = {**manifest, "screenshots": shots}
        session.flush()
    return submission


MEASUREMENT_KINDS = ("max_context", "profile")


def _missing_measurement_kinds(session: Session, recipe_id: int) -> list[str]:
    existing = set(
        session.scalars(
            select(models.RecipeMeasurement.kind).where(
                models.RecipeMeasurement.recipe_id == recipe_id
            )
        ).all()
    )
    return [kind for kind in MEASUREMENT_KINDS if kind not in existing]


def _record_measurement(
    session: Session,
    recipe_id: int,
    data: dict[str, Any],
    *,
    created_by: int | None = None,
) -> models.RecipeMeasurement:
    measurement = models.RecipeMeasurement(
        recipe_id=recipe_id,
        kind=data["kind"],
        label=data["label"],
        configured_max_context=data["configured_max_context"],
        tested=data["tested"],
        baseline_vram_mb=data["baseline_vram_mb"],
        peak_vram_mb=data["peak_vram_mb"],
        host_ram_peak_mb=data["host_ram_peak_mb"],
        prefill_tps=data["prefill_tps"],
        decode_tps=data["decode_tps"],
        load_time_s=data["load_time_s"],
        notes=data["notes"],
        raw=data["raw"],
        created_by=created_by,
    )
    session.add(measurement)
    session.flush()
    return measurement


def execute_run(
    session: Session,
    settings: Settings,
    atlas: Atlas,
    run: models.Run,
) -> None:
    recipe = session.get(models.Recipe, run.recipe_id)
    suite = session.get(models.Suite, run.suite_id)
    if recipe is None or suite is None:
        run.status = "failed"
        run.error = "missing recipe or suite"
        run.completed_at = models.utcnow()
        add_event(session, source="system", kind="run.status", run_id=run.id, data={"status": "failed", "error": run.error})
        session.commit()
        return

    run.status = "running"
    run.started_at = run.started_at or models.utcnow()
    add_event(session, source="system", kind="run.status", run_id=run.id, data={"status": "running"})
    session.commit()
    tasks = suite_tasks(session, suite.id)
    if not tasks:
        run.status = "failed"
        run.error = "suite has no tasks"
        run.completed_at = models.utcnow()
        add_event(session, source="system", kind="run.status", run_id=run.id, data={"status": "failed", "error": run.error})
        session.commit()
        return

    writer = EventWriter(session.get_bind())
    atlas_applied = False
    reused_total = 0
    try:
        # Build the reuse plan first: link compatible completed trials and only
        # create/execute trial slots that still need fresh evidence.
        n_trials = max(1, int(run.trials_per_task or 1))
        for task in tasks:
            own = list(
                session.scalars(
                    select(models.Trial)
                    .where(models.Trial.run_id == run.id, models.Trial.task_id == task.id)
                    .order_by(models.Trial.attempt_index)
                )
            )
            linked_ids = set(
                session.scalars(
                    select(models.RunReusedTrial.trial_id)
                    .join(models.Trial, models.Trial.id == models.RunReusedTrial.trial_id)
                    .where(
                        models.RunReusedTrial.run_id == run.id,
                        models.Trial.task_id == task.id,
                    )
                )
            )
            if run.reuse_existing:
                need = max(0, n_trials - len(own) - len(linked_ids))
                if need:
                    candidates = reusable_trials(
                        session, run.recipe_id, task.id, exclude_run_id=run.id
                    )
                    chosen = [
                        t
                        for t in candidates
                        if t.id not in linked_ids and t.run_id != run.id
                    ][:need]
                    for trial in chosen:
                        session.add(
                            models.RunReusedTrial(run_id=run.id, trial_id=trial.id)
                        )
                        linked_ids.add(trial.id)
            slots = max(0, n_trials - len(linked_ids))
            by_index = {t.attempt_index: t for t in own}
            for attempt_index in range(slots):
                if attempt_index not in by_index:
                    trial = models.Trial(
                        run_id=run.id,
                        task_id=task.id,
                        attempt_index=attempt_index,
                        status="pending",
                    )
                    session.add(trial)
                    session.flush()
                    by_index[attempt_index] = trial
            reused_total += len(linked_ids)
        session.commit()
        own_trials = list(
            session.scalars(select(models.Trial).where(models.Trial.run_id == run.id))
        )
        if reused_total:
            add_event(
                session,
                source="system",
                kind="run.reuse",
                run_id=run.id,
                data={
                    "recipe_id": recipe.id,
                    "suite_id": suite.id,
                    "reused_trials": reused_total,
                    "trials_to_run": sum(1 for t in own_trials if t.status != "completed"),
                },
            )
            session.commit()

        needs_execution = any(t.status != "completed" for t in own_trials)
        if not needs_execution:
            run.status = "completed"
            run.completed_at = models.utcnow()
            add_event(
                session,
                source="system",
                kind="run.status",
                run_id=run.id,
                data={
                    "status": "completed",
                    "reused_trials": reused_total,
                    "failed_trials": 0,
                },
            )
            session.commit()
            return

        atlas_applied = True
        missing_kinds = _missing_measurement_kinds(session, recipe.id)
        if missing_kinds:
            baseline = None
            load_time = None
            for idx, kind in enumerate(missing_kinds):
                label = "max-context" if kind == "max_context" else "profile"
                profile_settings = (
                    {} if kind == "max_context" else dict(DEFAULT_PROFILE_SETTINGS)
                )
                data = measure_recipe(
                    atlas,
                    settings.model_url,
                    recipe.engine,
                    _runtime_payload(recipe),
                    recipe.id,
                    kind=kind,
                    label=label,
                    profile=profile_settings,
                    apply=(idx == 0),
                    baseline_vram_mb=baseline,
                    load_time_s=load_time,
                )
                baseline = data["baseline_vram_mb"]
                load_time = data["load_time_s"]
                measurement = _record_measurement(
                    session, recipe.id, data, created_by=run.created_by
                )
                add_event(
                    session,
                    source="system",
                    kind="measurement.completed",
                    run_id=run.id,
                    data={
                        "recipe_id": recipe.id,
                        "measurement_id": measurement.id,
                        "kind": kind,
                        "label": label,
                        "auto": True,
                    },
                )
                session.commit()
            prepared = atlas.status()
            if not prepared.get("model_ready"):
                prepared = atlas.wait_ready(timeout_s=300)
        else:
            prepared = _prepare_model(atlas, recipe)
        reasoning = resolve_max_effort(recipe.engine, settings.model_url)
        run.atlas_state = {
            "applied": prepared.get("current") or {},
            "status": prepared,
            "reasoning": reasoning,
        }
        add_event(
            session,
            source="system",
            kind="run.atlas",
            run_id=run.id,
            data={
                "recipe_id": recipe.id,
                "engine": recipe.engine,
                "effective": (prepared.get("current") or {}),
                "ready": prepared.get("model_ready", True),
                "reasoning": reasoning,
            },
        )
        session.commit()

        for task in tasks:
            task_trials = list(
                session.scalars(
                    select(models.Trial)
                    .where(
                        models.Trial.run_id == run.id,
                        models.Trial.task_id == task.id,
                    )
                    .order_by(models.Trial.attempt_index)
                )
            )
            for trial in task_trials:
                attempt_index = trial.attempt_index
                if trial.status == "completed":
                    continue
                trial.status = "running"
                trial.started_at = models.utcnow()
                trial.error = ""
                add_event(
                    session,
                    source="system",
                    kind="trial.status",
                    run_id=run.id,
                    trial_id=trial.id,
                    data={
                        "status": "running",
                        "task_id": task.id,
                        "task_slug": task.slug,
                        "attempt_index": attempt_index,
                    },
                )
                session.commit()

                status_before = atlas.status()
                peak_before = _status_peak_vram(status_before)
                started = time.monotonic()
                try:
                    result = _run_trial(
                        session=session,
                        settings=settings,
                        atlas=atlas,
                        run=run,
                        recipe=recipe,
                        suite=suite,
                        task=task,
                        trial=trial,
                        attempt_index=attempt_index,
                        atlas_state=run.atlas_state,
                        reasoning=reasoning,
                        writer=writer,
                    )
                    status_after = atlas.status()
                    peak_after = _status_peak_vram(status_after)
                    peaks = [v for v in (peak_before, peak_after) if v is not None]
                    result.metrics.setdefault("peak_vram_mb", max(peaks) if peaks else None)
                    result.metrics.setdefault("baseline_vram_mb", peak_before)
                    result.metrics.setdefault("atlas_status", status_after)

                    submission = None
                    if result.artifact_dir is not None:
                        submission = store_submission(
                            session,
                            settings,
                            trial,
                            result.artifact_dir,
                            result.artifact_manifest,
                        )
                    trial.duration_s = round(time.monotonic() - started, 3)
                    trial.objective_score = result.objective_score
                    trial.objective_details = result.objective_details
                    trial.tokens = result.tokens
                    trial.metrics = result.metrics
                    trial.harbor_job = result.harbor_job
                    trial.error = result.error
                    trial.completed_at = models.utcnow()

                    requires_artifact = _task_runner_type(task, suite) in {"agentic", "simulated"}
                    if requires_artifact and result.artifact_dir is None:
                        trial.status = "failed"
                        trial.error = (
                            result.error
                            or "trial produced no static artifact (expected /workspace/dist/index.html)"
                        )
                    elif result.artifact_dir is not None or result.objective_score is not None:
                        trial.status = "completed"
                    else:
                        trial.status = "failed"
                        trial.error = result.error or "trial produced no artifact or objective score"
                except Exception as exc:  # noqa: BLE001
                    trial.status = "failed"
                    trial.error = str(exc)[:4000]
                    trial.completed_at = models.utcnow()
                    trial.duration_s = round(time.monotonic() - started, 3)
                add_event(
                    session,
                    source="system",
                    kind="trial.status",
                    run_id=run.id,
                    trial_id=trial.id,
                    data={
                        "status": trial.status,
                        "task_id": task.id,
                        "task_slug": task.slug,
                        "attempt_index": attempt_index,
                        "objective_score": trial.objective_score,
                        "duration_s": trial.duration_s,
                        "error": trial.error,
                    },
                )
                session.commit()

        final_trials = list(
            session.scalars(select(models.Trial).where(models.Trial.run_id == run.id))
        )
        failed = [t for t in final_trials if t.status != "completed"]
        run.status = "completed" if not failed else "completed_with_errors"
        run.completed_at = models.utcnow()
        add_event(
            session,
            source="system",
            kind="run.status",
            run_id=run.id,
            data={
                "status": run.status,
                "failed_trials": len(failed),
                "reused_trials": reused_total,
            },
        )
        session.commit()
    except Exception as exc:  # noqa: BLE001
        run.status = "failed"
        run.error = str(exc)[:4000]
        run.completed_at = models.utcnow()
        add_event(session, source="system", kind="run.status", run_id=run.id, data={"status": "failed", "error": run.error})
        session.commit()
    finally:
        writer.flush()
        if atlas_applied:
            try:
                atlas.restore()
            except Exception:
                pass


def _task_runner_type(task: models.Task, suite: models.Suite) -> str:
    runner = (task.runner_type or "").strip()
    if runner:
        return runner
    return suite.runner_type


def _task_manifest(suite: models.Suite, runner_type: str) -> dict[str, Any]:
    manifest = suite.manifest or {}
    nested = manifest.get(runner_type)
    if isinstance(nested, dict):
        return nested
    return manifest


def _run_trial(
    *,
    session: Session,
    settings: Settings,
    atlas: Atlas,
    run: models.Run,
    recipe: models.Recipe,
    suite: models.Suite,
    task: models.Task,
    trial: models.Trial,
    attempt_index: int,
    atlas_state: dict[str, Any],
    reasoning: dict[str, Any] | None = None,
    writer: EventWriter,
) -> Any:
    from .runners.base import TrialResult

    def simulated_stream() -> None:
        rid = f"sim-{uuid.uuid4().hex[:10]}"
        writer.emit(
            source="model",
            kind="model.request_started",
            run_id=run.id,
            trial_id=trial.id,
            request_id=rid,
            data={"model": "simulated", "stream": True, "path": "simulated"},
            force=True,
        )
        for piece in ("Planning the layout and content…\n", "Building the page structure and styles…\n"):
            writer.emit(
                source="model",
                kind="model.reasoning",
                run_id=run.id,
                trial_id=trial.id,
                request_id=rid,
                data={"text": piece},
            )
        for piece in ("<html>", "<head>…</head>", "<body>…</body></html>"):
            writer.emit(
                source="model",
                kind="model.content",
                run_id=run.id,
                trial_id=trial.id,
                request_id=rid,
                data={"text": piece},
            )
        writer.emit(
            source="model",
            kind="model.request_finished",
            run_id=run.id,
            trial_id=trial.id,
            request_id=rid,
            data={"status": 200, "simulated": True},
            force=True,
        )

    runner_type = _task_runner_type(task, suite)
    manifest = dict(_task_manifest(suite, runner_type))
    if reasoning:
        fields = request_fields(reasoning)
        value = reasoning.get("value")
        if value:
            manifest["reasoning_effort"] = value
            if reasoning.get("mode") == "chat_template_kwargs":
                manifest["chat_template_kwargs"] = {"reasoning_effort": value}

    if settings.simulate_runs:
        simulated_stream()
        if runner_type == "arc":
            seed = hashlib.sha256(
                f"{run.id}|{task.id}|{attempt_index}|{recipe.id}".encode()
            ).digest()
            return TrialResult(
                objective_score=1.0 if seed[0] % 2 == 0 else 0.0,
                objective_details={"simulated": True},
                tokens={"prompt_tokens": 1234, "completion_tokens": 256},
                metrics={"wall_s": 1.2},
            )
        tmp = settings.runs_dir / f"run-{run.id}" / f"task-{task.id}-a{attempt_index}"
        return run_simulated_trial(
            task_slug=task.slug,
            task_prompt=task.prompt,
            recipe_name=recipe.name,
            attempt_index=attempt_index,
            target_dir=tmp,
        )

    if not settings.model_url:
        raise RuntimeError("LLM_BENCH_MODEL_URL is not configured")
    if runner_type == "arc":
        def on_model_event(kind: str, text: str, meta: dict[str, Any]) -> None:
            request_id = meta.get("request_id")
            data = {k: v for k, v in meta.items() if k != "request_id"}
            if text:
                data["text"] = text
            writer.emit(
                source="model",
                kind=kind,
                run_id=run.id,
                trial_id=trial.id,
                request_id=request_id,
                data=data,
                force=kind in {"model.request_started", "model.request_finished", "model.error"},
            )

        return run_arc_trial(
            task_config=task.config or {},
            manifest=manifest,
            model_url=settings.model_url,
            model="local",
            on_event=on_model_event,
        )
    if runner_type == "simulated":
        simulated_stream()
        tmp = settings.runs_dir / f"run-{run.id}" / f"task-{task.id}-a{attempt_index}"
        return run_simulated_trial(
            task_slug=task.slug,
            task_prompt=task.prompt,
            recipe_name=recipe.name,
            attempt_index=attempt_index,
            target_dir=tmp,
        )
    if runner_type == "agentic":
        token_row = session.scalar(
            select(models.TrialIngestToken).where(models.TrialIngestToken.trial_id == trial.id)
        )
        if token_row is None:
            token_row = models.TrialIngestToken(
                trial_id=trial.id, token=secrets.token_urlsafe(32)
            )
            session.add(token_row)
            session.commit()
        model_event_url = f"{settings.internal_url.rstrip('/')}/api/v1/internal/model-events/{token_row.token}"
        task_dir = prepare_task_dir(
            settings,
            suite_id=suite.id,
            suite_name=suite.name,
            suite_version=suite.version,
            task_slug=task.slug,
            task_prompt=task.prompt,
            task_config=task.config or {},
        )
        return run_harbor_trial(
            settings,
            task_dir=task_dir,
            run_id=run.id,
            trial_id=trial.id or 0,
            attempt_index=attempt_index,
            suite_manifest=manifest,
            task_config=task.config or {},
            model_event_ingest_url=model_event_url,
            reasoning=reasoning,
        )
    raise RuntimeError(f"unknown task runner type: {runner_type}")


def execute_measurement_job(
    session: Session, settings: Settings, atlas: Atlas, job: models.MeasurementJob
) -> None:
    recipe = session.get(models.Recipe, job.recipe_id)
    if recipe is None:
        job.status = "failed"
        job.error = "missing recipe"
        job.completed_at = models.utcnow()
        add_event(session, source="system", kind="measurement.status", data={"job_id": job.id, "recipe_id": job.recipe_id, "status": "failed", "error": job.error})
        session.commit()
        return
    job.status = "running"
    job.started_at = models.utcnow()
    add_event(session, source="system", kind="measurement.status", data={"job_id": job.id, "recipe_id": recipe.id, "kind": job.kind, "status": "running"})
    session.commit()
    applied = True
    try:
        data = measure_recipe(
            atlas,
            settings.model_url,
            recipe.engine,
            _runtime_payload(recipe),
            recipe.id,
            kind=job.kind,
            label=job.label or job.kind,
            profile=job.settings or {},
        )
        measurement = _record_measurement(
            session, recipe.id, data, created_by=job.created_by
        )
        job.status = "completed"
        job.completed_at = models.utcnow()
        add_event(session, source="system", kind="measurement.status", data={"job_id": job.id, "recipe_id": recipe.id, "kind": job.kind, "status": "completed", "measurement_id": measurement.id})
        session.commit()
    except Exception as exc:  # noqa: BLE001
        job.status = "failed"
        job.error = str(exc)[:4000]
        job.completed_at = models.utcnow()
        add_event(session, source="system", kind="measurement.status", data={"job_id": job.id, "recipe_id": job.recipe_id, "status": "failed", "error": job.error})
        session.commit()
    finally:
        if applied:
            try:
                atlas.restore()
            except Exception:
                pass


def claim_next(
    session: Session,
    model_cls: type[models.Run] | type[models.MeasurementJob],
) -> Any | None:
    stmt = select(model_cls).where(model_cls.status == "queued").order_by(model_cls.id).limit(1)
    try:
        if session.bind is not None and session.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update(skip_locked=True)
    except Exception:
        pass
    found = session.scalar(stmt)
    if found is not None:
        found.status = "running"
        session.commit()
    return found


def process_one(
    session: Session,
    settings: Settings,
    atlas: Atlas,
    *,
    prefer_measurement: bool = True,
) -> bool:
    order = (
        [models.MeasurementJob, models.Run]
        if prefer_measurement
        else [models.Run, models.MeasurementJob]
    )
    for model_cls in order:
        job = claim_next(session, model_cls)
        if job is None:
            continue
        if model_cls is models.Run:
            execute_run(session, settings, atlas, job)
        else:
            execute_measurement_job(session, settings, atlas, job)
        return True
    return False


def recover_interrupted(session: Session) -> None:
    """Requeue work interrupted by a worker restart and reset partial trials."""
    for run in session.scalars(select(models.Run).where(models.Run.status == "running")).all():
        run.status = "queued"
        run.error = "requeued after worker restart"
        for trial in run.trials:
            if trial.status == "running":
                trial.status = "pending"
    for job in session.scalars(
        select(models.MeasurementJob).where(models.MeasurementJob.status == "running")
    ).all():
        job.status = "queued"
    session.commit()


def main() -> None:
    settings = get_settings()
    engine = make_engine(settings)
    init_db(engine)
    factory = make_sessionmaker(engine)
    atlas = build_atlas(settings)
    with factory() as session:
        recover_interrupted(session)
    try:
        atlas.restore()
    except Exception:
        pass
    running = True

    def _stop(signum, frame):  # noqa: ANN001
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    while running:
        session = factory()
        try:
            did = process_one(session, settings, atlas)
        except Exception:
            import logging

            logging.getLogger("llm-bench.worker").exception("worker iteration failed")
            did = False
        finally:
            session.close()
        if not did:
            time.sleep(settings.worker_poll_seconds)


if __name__ == "__main__":
    main()
