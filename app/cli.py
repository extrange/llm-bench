from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from . import models
from .config import get_settings
from .db import init_db, make_engine, make_sessionmaker
from .worker import process_one
from .atlas import build_atlas


def _factory():
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.submissions_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings)
    init_db(engine)
    return settings, make_sessionmaker(engine)()


def seed_demo(args: argparse.Namespace) -> int:
    settings, session = _factory()
    recipe_ids = []
    for idx, (name, quant, engine) in enumerate(
        [
            ("demo-qwen4-iq4xs", "IQ4_XS", "llama_cpp"),
            ("demo-qwen4-q8", "Q8_0", "llama_cpp"),
        ]
    ):
        recipe = session.scalar(select(models.Recipe).where(models.Recipe.name == name))
        if recipe is None:
            recipe = models.Recipe(
                name=name,
                engine=engine,
                family="Qwen4-35B-A3B",
                format="gguf",
                quant=quant,
                params_total_b=35.0,
                params_active_b=3.0,
                bpw=4.5 if quant == "IQ4_XS" else 8.5,
                notes="Demo model; replace with real files and recipes.",
                payload={"preset": {"ctx-size": 262144}},
                description="Demo recipe",
            )
            session.add(recipe)
            session.flush()
        recipe_ids.append(recipe.id)
    suite = session.scalar(
        select(models.Suite).where(models.Suite.name == "demo-web-design", models.Suite.version == 1)
    )
    if suite is None:
        suite = models.Suite(
            name="demo-web-design",
            version=1,
            runner_type="simulated",
            description="Demo static web prompts (simulated artifacts)",
            manifest={"reasoning_effort": "high", "max_turns": 40},
        )
        session.add(suite)
        session.flush()
        prompts = [
            ("coffee-shop-landing", "Design a warm, modern landing page for a neighborhood coffee roastery called Ember & Oak."),
            ("trail-guide", "Design a responsive landing page for a weekend hiking guide service in the Blue Mountains."),
            ("synth-museum", "Design an editorial landing page for a small museum of vintage synthesizers."),
        ]
        for position, (slug, prompt) in enumerate(prompts):
            task = models.Task(
                task_key=slug,
                revision=1,
                slug=slug,
                name=slug.replace("-", " ").title(),
                prompt=prompt,
                config={"timeout_seconds": 600},
            )
            session.add(task)
            session.flush()
            session.add(models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position))
    session.commit()
    if args.runs:
        for rid in recipe_ids:
            session.add(
                models.Run(
                    recipe_id=rid,
                    suite_id=suite.id,
                    harness_version="demo",
                    trials_per_task=3,
                    status="queued",
                    settings={"demo": True},
                )
            )
        session.commit()
    print(json.dumps({"recipes": recipe_ids, "suite_id": suite.id, "queued_runs": bool(args.runs)}))
    return 0


def process_once(args: argparse.Namespace) -> int:
    settings, session = _factory()
    atlas = build_atlas(settings)
    did = process_one(session, settings, atlas)
    print(json.dumps({"processed": did}))
    return 0


def import_arc(args: argparse.Namespace) -> int:
    settings, session = _factory()
    data_dir = Path(args.path) if args.path else settings.arc_data_dir
    if not data_dir.is_dir():
        print(f"not a directory: {data_dir}", file=sys.stderr)
        return 1
    suite = session.scalar(
        select(models.Suite).where(models.Suite.name == "arc-agi-2", models.Suite.runner_type == "arc")
    )
    if suite is None:
        suite = models.Suite(
            name="arc-agi-2",
            version=1,
            runner_type="arc",
            description="ARC-AGI-2 evaluation tasks (official prompts/scoring)",
            manifest={
                "max_tokens": 24576,
                "temperature": 0.0,
                "reasoning_effort": "xhigh",
                "request_timeout_s": 7200,
            },
        )
        session.add(suite)
        session.flush()
    existing = set(
        session.scalars(
            select(models.SuiteTask.task_id).where(models.SuiteTask.suite_id == suite.id)
        )
    )
    added = 0
    for position, path in enumerate(sorted(data_dir.glob("*.json"))):
        if session.scalar(
            select(models.Task.id).where(
                models.Task.task_key == path.stem, models.Task.revision == 1
            )
        ) is not None:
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
            config={"task": data},
        )
        session.add(task)
        session.flush()
        if task.id not in existing:
            session.add(
                models.SuiteTask(suite_id=suite.id, task_id=task.id, position=position)
            )
            added += 1
    session.commit()
    print(json.dumps({"suite_id": suite.id, "added": added}))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="llm-bench")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("seed-demo")
    p.add_argument("--runs", action="store_true", help="also queue demo runs")
    p.set_defaults(func=seed_demo)
    p = sub.add_parser("process-once")
    p.set_defaults(func=process_once)
    p = sub.add_parser("import-arc")
    p.add_argument("path", nargs="?")
    p.set_defaults(func=import_arc)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
