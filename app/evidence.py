from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import models


def suite_tasks(session: Session, suite_id: int) -> list[models.Task]:
    return list(
        session.scalars(
            select(models.Task)
            .join(models.SuiteTask, models.SuiteTask.task_id == models.Task.id)
            .where(models.SuiteTask.suite_id == suite_id)
            .order_by(models.SuiteTask.position, models.SuiteTask.task_id)
        )
    )


def reusable_trials(
    session: Session,
    recipe_id: int,
    task_id: int,
    *,
    exclude_run_id: int | None = None,
) -> list[models.Trial]:
    stmt = (
        select(models.Trial)
        .join(models.Run, models.Trial.run_id == models.Run.id)
        .where(
            models.Run.recipe_id == recipe_id,
            models.Trial.task_id == task_id,
            models.Trial.status == "completed",
        )
        .order_by(models.Trial.id)
    )
    if exclude_run_id is not None:
        stmt = stmt.where(models.Trial.run_id != exclude_run_id)
    return list(session.scalars(stmt))


def coverage_for_tasks(session: Session, task_ids: list[int]) -> dict[int, dict[str, int]]:
    out: dict[int, dict[str, int]] = {
        task_id: {"recipes": 0, "trials": 0, "ratings": 0, "versions": 0}
        for task_id in task_ids
    }
    if not task_ids:
        return out
    trial_rows = session.execute(
        select(
            models.Trial.task_id,
            func.count(models.Trial.id),
            func.count(func.distinct(models.Run.recipe_id)),
        )
        .join(models.Run, models.Trial.run_id == models.Run.id)
        .where(
            models.Trial.task_id.in_(task_ids),
            models.Trial.status == "completed",
        )
        .group_by(models.Trial.task_id)
    ).all()
    for task_id, trials, recipes in trial_rows:
        out[int(task_id)] = {
            **out[int(task_id)],
            "trials": int(trials),
            "recipes": int(recipes),
        }
    rating_rows = session.execute(
        select(models.Rating.task_id, func.count(models.Rating.id))
        .where(models.Rating.task_id.in_(task_ids))
        .group_by(models.Rating.task_id)
    ).all()
    for task_id, ratings in rating_rows:
        out[int(task_id)]["ratings"] = int(ratings)
    version_rows = session.execute(
        select(models.SuiteTask.task_id, func.count(func.distinct(models.SuiteTask.suite_id)))
        .join(models.Suite, models.Suite.id == models.SuiteTask.suite_id)
        .where(
            models.SuiteTask.task_id.in_(task_ids),
            models.Suite.archived.is_(False),
            models.Suite.name == "benchmark",
            models.Suite.version_label != "",
        )
        .group_by(models.SuiteTask.task_id)
    ).all()
    for task_id, versions in version_rows:
        out[int(task_id)]["versions"] = int(versions)
    return out


def run_reuse_preview(
    session: Session,
    *,
    recipe_id: int,
    suite_id: int,
    trials_per_task: int,
    reuse_existing: bool,
) -> dict[str, Any]:
    tasks = suite_tasks(session, suite_id)
    n = max(1, int(trials_per_task))
    covered_rows = session.execute(
        select(models.Trial.task_id, func.count(models.Trial.id))
        .join(models.Run, models.Trial.run_id == models.Run.id)
        .where(
            models.Run.recipe_id == recipe_id,
            models.Trial.task_id.in_([t.id for t in tasks]),
            models.Trial.status == "completed",
        )
        .group_by(models.Trial.task_id)
    ).all() if tasks else []
    available = {int(task_id): int(count) for task_id, count in covered_rows}
    items = []
    total_reused = 0
    total_to_run = 0
    tasks_to_run = 0
    for task in tasks:
        have = available.get(task.id, 0)
        reused = min(have, n) if reuse_existing else 0
        to_run = max(0, n - reused)
        total_reused += reused
        total_to_run += to_run
        if to_run:
            tasks_to_run += 1
        items.append(
            {
                "task_id": task.id,
                "task_key": task.task_key,
                "slug": task.slug,
                "name": task.name or task.slug,
                "runner_type": task.runner_type or "agentic",
                "available": have,
                "reused": reused,
                "to_run": to_run,
            }
        )
    return {
        "suite_id": suite_id,
        "recipe_id": recipe_id,
        "trials_per_task": n,
        "reuse_existing": reuse_existing,
        "tasks": items,
        "total_trials": len(tasks) * n,
        "reused_trials": total_reused,
        "trials_to_run": total_to_run,
        "tasks_to_run": tasks_to_run,
    }
