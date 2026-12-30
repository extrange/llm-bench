from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import Settings
from .models import Base


def make_engine(settings: Settings) -> Engine:
    url = settings.database_url
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def _add_column(engine: Engine, table: str, column: str, ddl: str) -> None:
    inspector = inspect(engine)
    if column in {c["name"] for c in inspector.get_columns(table)}:
        return
    with engine.begin() as conn:
        conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {ddl}'))


def _drop_column(engine: Engine, table: str, column: str) -> None:
    inspector = inspect(engine)
    if column not in {c["name"] for c in inspector.get_columns(table)}:
        return
    try:
        with engine.begin() as conn:
            conn.execute(text(f'ALTER TABLE {table} DROP COLUMN {column}'))
    except Exception:
        pass


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return value
    return value


def _migrate_task_library(engine: Engine) -> None:
    """Move suite-owned Task rows into a shared task library + suite_tasks links."""
    inspector = inspect(engine)
    if "tasks" not in inspector.get_table_names():
        return
    task_columns = {c["name"] for c in inspector.get_columns("tasks")}
    if "suite_id" not in task_columns:
        return
    with engine.begin() as conn:
        suites = conn.execute(
            text("SELECT id, name, version, version_label, archived FROM suites")
        ).mappings().all()
        tasks = conn.execute(
            text(
                "SELECT id, suite_id, slug, name, prompt, runner_type, config "
                "FROM tasks ORDER BY id"
            )
        ).mappings().all()
        suite_by_id = {int(row["id"]): row for row in suites}

        def suite_priority(suite_id: int) -> tuple[int, int, int]:
            suite = suite_by_id.get(int(suite_id)) or {}
            is_canonical = (
                suite.get("name") == "benchmark"
                and bool(suite.get("version_label"))
                and not suite.get("archived")
            )
            return (0 if is_canonical else 1, -int(suite.get("version") or 0), int(suite_id))

        def signature(row: Any) -> tuple[Any, ...]:
            return (
                (row["name"] or "").strip(),
                (row["prompt"] or "").strip(),
                (row["runner_type"] or "agentic").strip(),
                json.dumps(_json_value(row["config"]) or {}, sort_keys=True, default=str),
            )

        by_slug: dict[str, list[Any]] = defaultdict(list)
        for row in tasks:
            by_slug[(row["slug"] or f"task-{row['id']}").strip()].append(row)

        duplicate_map: dict[int, int] = {}
        surviving_updates: list[tuple[str, int, int]] = []
        for slug, rows in by_slug.items():
            rows.sort(key=lambda r: (suite_priority(int(r["suite_id"])), int(r["id"])))
            groups: list[list[Any]] = []
            for row in rows:
                sig = signature(row)
                for group in groups:
                    if signature(group[0]) == sig:
                        group.append(row)
                        break
                else:
                    groups.append([row])
            # Preserve logical revision order by the earliest task id in each variant.
            groups.sort(key=lambda g: min(int(r["id"]) for r in g))
            for revision, group in enumerate(groups, start=1):
                canonical = int(group[0]["id"])
                surviving_updates.append((slug[:160], revision, canonical))
                for other in group[1:]:
                    duplicate_map[int(other["id"])] = canonical

        for old_id, new_id in duplicate_map.items():
            conn.execute(
                text("UPDATE trials SET task_id = :new WHERE task_id = :old"),
                {"new": new_id, "old": old_id},
            )
            conn.execute(
                text("UPDATE ratings SET task_id = :new WHERE task_id = :old"),
                {"new": new_id, "old": old_id},
            )
        for key, revision, task_id in surviving_updates:
            conn.execute(
                text("UPDATE tasks SET task_key = :key, revision = :revision WHERE id = :id"),
                {"key": key, "revision": revision, "id": task_id},
            )
        for old_id in duplicate_map:
            conn.execute(text("DELETE FROM tasks WHERE id = :id"), {"id": old_id})

        # Seed suite membership from the old suite_id ownership, preserving order.
        positions: dict[int, int] = defaultdict(int)
        seen_links: set[tuple[int, int]] = set()
        existing_links = {
            (int(r["suite_id"]), int(r["task_id"]))
            for r in conn.execute(text("SELECT suite_id, task_id FROM suite_tasks")).mappings()
        }
        for row in sorted(tasks, key=lambda r: int(r["id"])):
            suite_id = int(row["suite_id"])
            task_id = duplicate_map.get(int(row["id"]), int(row["id"]))
            link = (suite_id, task_id)
            if link in seen_links or link in existing_links:
                continue
            seen_links.add(link)
            pos = positions[suite_id]
            positions[suite_id] += 1
            conn.execute(
                text(
                    "INSERT INTO suite_tasks (suite_id, task_id, position) "
                    "VALUES (:suite_id, :task_id, :position)"
                ),
                {"suite_id": suite_id, "task_id": task_id, "position": pos},
            )

        if engine.dialect.name.startswith("postgres"):
            conn.execute(text("ALTER TABLE tasks DROP CONSTRAINT IF EXISTS uq_task_suite_slug"))
            conn.execute(text("ALTER TABLE tasks DROP COLUMN IF EXISTS suite_id"))
        else:
            try:
                conn.execute(text("ALTER TABLE tasks DROP COLUMN suite_id"))
            except Exception:
                pass
    # Make the library identity unique after backfill.
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS uq_task_key_revision "
                    "ON tasks (task_key, revision)"
                )
            )
    except Exception:
        pass


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    bool_default = "FALSE" if engine.dialect.name.startswith("postgres") else "0"
    true_default = "TRUE" if engine.dialect.name.startswith("postgres") else "1"
    # Lightweight additive migrations for databases created before suite versioning.
    _add_column(engine, "suites", "version_label", "VARCHAR(40) NOT NULL DEFAULT ''")
    _add_column(engine, "suites", "is_current", f"BOOLEAN NOT NULL DEFAULT {bool_default}")
    _add_column(engine, "suites", "archived", f"BOOLEAN NOT NULL DEFAULT {bool_default}")
    _add_column(engine, "tasks", "runner_type", "VARCHAR(40) NOT NULL DEFAULT 'agentic'")
    _add_column(engine, "tasks", "task_key", "VARCHAR(160) NOT NULL DEFAULT ''")
    _add_column(engine, "tasks", "revision", "INTEGER NOT NULL DEFAULT 1")
    _add_column(engine, "runs", "reuse_existing", f"BOOLEAN NOT NULL DEFAULT {true_default}")
    _migrate_task_library(engine)

    # Remove old template table and legacy preset flag.
    if "recipe_templates" in inspect(engine).get_table_names():
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE recipe_templates"))
    recipe_columns = {c["name"] for c in inspect(engine).get_columns("recipes")}
    if "is_preset" in recipe_columns:
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM recipe_measurements WHERE recipe_id IN (SELECT id FROM recipes WHERE is_preset = TRUE AND id NOT IN (SELECT recipe_id FROM runs))"))
            conn.execute(text("DELETE FROM recipes WHERE is_preset = TRUE AND id NOT IN (SELECT recipe_id FROM runs)"))
            conn.execute(text("UPDATE recipes SET is_preset = FALSE WHERE is_preset = TRUE"))
        _drop_column(engine, "recipes", "is_preset")

    # Flatten model metadata from model_artifacts into recipes.
    for col, ddl in [
        ("reasoning_effort", "VARCHAR(40) NOT NULL DEFAULT 'max'"),
        ("family", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("format", "VARCHAR(40) NOT NULL DEFAULT ''"),
        ("quant", "VARCHAR(100) NOT NULL DEFAULT ''"),
        ("source_url", "TEXT NOT NULL DEFAULT ''"),
        ("source_revision", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("file_path", "TEXT NOT NULL DEFAULT ''"),
        ("file_hash", "VARCHAR(200) NOT NULL DEFAULT ''"),
        ("file_size_bytes", "INTEGER"),
        ("params_total_b", "FLOAT"),
        ("params_active_b", "FLOAT"),
        ("bpw", "FLOAT"),
        ("notes", "TEXT NOT NULL DEFAULT ''"),
    ]:
        _add_column(engine, "recipes", col, ddl)

    tables = set(inspect(engine).get_table_names())
    recipe_columns = {c["name"] for c in inspect(engine).get_columns("recipes")}
    if "artifact_id" in recipe_columns and "model_artifacts" in tables:
        with engine.begin() as conn:
            rows = conn.execute(
                text(
                    "SELECT r.id AS rid, a.family, a.format, a.quant, a.source_url, a.source_revision, "
                    "a.file_path, a.file_hash, a.file_size_bytes, a.params_total_b, a.params_active_b, a.bpw, a.notes "
                    "FROM recipes r JOIN model_artifacts a ON r.artifact_id = a.id"
                )
            ).mappings().all()
            for row in rows:
                conn.execute(
                    text(
                        "UPDATE recipes SET family=:family, format=:format, quant=:quant, source_url=:source_url, "
                        "source_revision=:source_revision, file_path=:file_path, file_hash=:file_hash, "
                        "file_size_bytes=:file_size_bytes, params_total_b=:params_total_b, "
                        "params_active_b=:params_active_b, bpw=:bpw WHERE id=:rid"
                    ),
                    dict(row),
                )
        _drop_column(engine, "recipes", "artifact_id")
    if "model_artifacts" in tables:
        with engine.begin() as conn:
            conn.execute(text("DROP TABLE model_artifacts"))
    if "runtime_version" in recipe_columns:
        _drop_column(engine, "recipes", "runtime_version")
    # Older databases have NOT NULL version column from the removed recipe versioning.
    recipe_columns = {c["name"] for c in inspect(engine).get_columns("recipes")}
    if "version" in recipe_columns and engine.dialect.name.startswith("postgres"):
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE recipes ALTER COLUMN version SET DEFAULT 1"))


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
