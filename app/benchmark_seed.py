from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .arc_seed import ARC_MANIFEST, resolve_arc_data_dir
from .config import Settings
from .web_suites import BASE_MANIFEST, SMOKE_TASKS

CANONICAL_SUITE_NAME = "benchmark"
CANONICAL_V0_ARC_SLUG = "eee78d87"
CANONICAL_V0_WEB_SLUG = "coffee-roastery-landing"


def _v01_arc_task(settings: Settings) -> dict[str, Any] | None:
    data_dir = resolve_arc_data_dir(settings)
    if data_dir is None:
        return None
    path = data_dir / f"{CANONICAL_V0_ARC_SLUG}.json"
    if not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        "slug": CANONICAL_V0_ARC_SLUG,
        "name": f"ARC {CANONICAL_V0_ARC_SLUG}",
        "prompt": "ARC-AGI-2 puzzle; prompts are generated per test pair at run time.",
        "runner_type": "arc",
        "config": {"task": data},
    }


def _v01_web_task() -> dict[str, Any] | None:
    for spec in SMOKE_TASKS:
        if spec["slug"] == CANONICAL_V0_WEB_SLUG:
            return {
                "slug": spec["slug"],
                "name": spec["name"],
                "prompt": spec["prompt"],
                "runner_type": "agentic",
                "config": {
                    "timeout_seconds": spec.get("timeout_seconds", 1200),
                    "max_turns": 120,
                },
            }
    return None


def _create_v01(session: Session, settings: Settings) -> models.Suite:
    tasks = [t for t in (_v01_arc_task(settings), _v01_web_task()) if t is not None]
    suite = models.Suite(
        name=CANONICAL_SUITE_NAME,
        version=1,
        version_label="v0.1",
        is_current=True,
        archived=False,
        runner_type="mixed",
        description="v0.1 smoke suite: 1 ARC-AGI-2 evaluation task + 1 agentic web design task",
        manifest={"arc": dict(ARC_MANIFEST), "agentic": dict(BASE_MANIFEST)},
    )
    session.add(suite)
    session.flush()
    for position, spec in enumerate(tasks):
        task = models.Task(
            task_key=spec["slug"],
            revision=1,
            slug=spec["slug"],
            name=spec["name"],
            prompt=spec["prompt"],
            runner_type=spec["runner_type"],
            config=spec["config"],
        )
        session.add(task)
        session.flush()
        session.add(models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position))
    session.flush()
    return suite


def seed_benchmark_suite(session: Session, settings: Settings) -> None:
    changed = False
    suites = session.scalars(select(models.Suite)).all()
    for suite in suites:
        is_canonical = suite.name == CANONICAL_SUITE_NAME and bool(suite.version_label)
        if not is_canonical:
            if not suite.archived:
                suite.archived = True
                changed = True
            if suite.is_current:
                suite.is_current = False
                changed = True

    canonical = session.scalar(
        select(models.Suite)
        .where(models.Suite.name == CANONICAL_SUITE_NAME, models.Suite.version_label != "")
        .order_by(models.Suite.version.desc())
    )
    if canonical is None:
        _create_v01(session, settings)
        changed = True
    if changed:
        session.commit()


def get_current_suite(session: Session) -> models.Suite | None:
    suite = session.scalar(
        select(models.Suite)
        .where(
            models.Suite.name == CANONICAL_SUITE_NAME,
            models.Suite.version_label != "",
            models.Suite.archived.is_(False),
            models.Suite.is_current.is_(True),
        )
        .order_by(models.Suite.version.desc())
    )
    if suite is not None:
        return suite
    return session.scalar(
        select(models.Suite)
        .where(
            models.Suite.name == CANONICAL_SUITE_NAME,
            models.Suite.version_label != "",
            models.Suite.archived.is_(False),
        )
        .order_by(models.Suite.version.desc())
    )
