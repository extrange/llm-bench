from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models
from .config import Settings

BUNDLED_ARC_DIR = Path(__file__).resolve().parent.parent / "seed" / "arc-agi-2" / "evaluation"

ARC_MANIFEST: dict[str, Any] = {
    "max_tokens": 24576,
    "temperature": 0.0,
    "reasoning_effort": "xhigh",
    "request_timeout_s": 7200,
}


def resolve_arc_data_dir(settings: Settings) -> Path | None:
    if settings.arc_data_dir.is_dir() and any(settings.arc_data_dir.glob("*.json")):
        return settings.arc_data_dir
    if BUNDLED_ARC_DIR.is_dir() and any(BUNDLED_ARC_DIR.glob("*.json")):
        return BUNDLED_ARC_DIR
    return None


def seed_builtin_arc_suite(session: Session, settings: Settings) -> None:
    data_dir = resolve_arc_data_dir(settings)
    if data_dir is None:
        return
    suite = session.scalar(
        select(models.Suite).where(
            models.Suite.name == "arc-agi-2", models.Suite.runner_type == "arc"
        )
    )
    changed = False
    if suite is None:
        suite = models.Suite(
            name="arc-agi-2",
            version=1,
            runner_type="arc",
            description="ARC-AGI-2 public evaluation tasks (official prompts and grid-exact scoring)",
            manifest=dict(ARC_MANIFEST),
        )
        session.add(suite)
        session.flush()
        changed = True
    existing_ids = set(
        session.scalars(
            select(models.SuiteTask.task_id).where(models.SuiteTask.suite_id == suite.id)
        )
    )
    for position, path in enumerate(sorted(data_dir.glob("*.json"))):
        task = session.scalar(
            select(models.Task).where(models.Task.task_key == path.stem, models.Task.revision == 1)
        )
        if task is not None:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        task = models.Task(
            task_key=path.stem,
            revision=1,
            slug=path.stem,
            name=f"ARC {path.stem}",
            prompt="ARC-AGI-2 puzzle; prompts are generated per test pair at run time.",
            runner_type="arc",
            config={"task": data},
        )
        session.add(task)
        session.flush()
        if task.id not in existing_ids:
            session.add(
                models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position)
            )
            changed = True
    if changed:
        session.commit()
