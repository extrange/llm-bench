from __future__ import annotations

import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from . import models


def add_event(
    session: Session,
    *,
    source: str = "system",
    kind: str = "",
    run_id: int | None = None,
    trial_id: int | None = None,
    request_id: str | None = None,
    level: str = "info",
    message: str = "",
    data: dict[str, Any] | None = None,
) -> models.Event:
    event = models.Event(
        run_id=run_id,
        trial_id=trial_id,
        source=source,
        kind=kind,
        request_id=request_id,
        level=level,
        message=message[:20000] if message else "",
        data=data or {},
    )
    session.add(event)
    return event


def serialize_event(event: models.Event) -> dict[str, Any]:
    created = event.created_at
    return {
        "id": event.id,
        "run_id": event.run_id,
        "trial_id": event.trial_id,
        "source": event.source,
        "kind": event.kind,
        "request_id": event.request_id,
        "level": event.level,
        "message": event.message,
        "data": event.data or {},
        "created_at": created.isoformat() if created else None,
    }


def fetch_events(
    session: Session,
    *,
    after_id: int = 0,
    run_id: int | None = None,
    source: str | None = None,
    limit: int = 1000,
) -> list[models.Event]:
    stmt = select(models.Event).where(models.Event.id > after_id).order_by(models.Event.id).limit(limit)
    if run_id is not None:
        stmt = stmt.where(models.Event.run_id == run_id)
    if source is not None:
        stmt = stmt.where(models.Event.source == source)
    return list(session.scalars(stmt))


class EventWriter:
    """Thread-safe buffered event writer for worker/model callbacks."""

    def __init__(self, engine: Engine, *, flush_interval: float = 0.15, max_batch: int = 40):
        self.factory = sessionmaker(bind=engine, expire_on_commit=False)
        self.flush_interval = flush_interval
        self.max_batch = max_batch
        self._buffer: list[models.Event] = []
        self._lock = threading.Lock()
        self._last_flush = time.monotonic()

    def emit(
        self,
        *,
        source: str = "system",
        kind: str = "",
        run_id: int | None = None,
        trial_id: int | None = None,
        request_id: str | None = None,
        level: str = "info",
        message: str = "",
        data: dict[str, Any] | None = None,
        force: bool = False,
    ) -> None:
        delta_kinds = {"model.reasoning", "model.content", "model.tool_call"}
        with self._lock:
            merged = False
            if kind in delta_kinds and data and isinstance(data.get("text"), str) and self._buffer:
                last = self._buffer[-1]
                if (
                    last.kind == kind
                    and last.request_id == request_id
                    and last.run_id == run_id
                    and last.trial_id == trial_id
                    and isinstance(last.data, dict)
                    and isinstance(last.data.get("text"), str)
                ):
                    last.data = {**last.data, "text": last.data["text"] + data["text"]}
                    merged = True
            if not merged:
                self._buffer.append(
                    models.Event(
                        run_id=run_id,
                        trial_id=trial_id,
                        source=source,
                        kind=kind,
                        request_id=request_id,
                        level=level,
                        message=message[:20000] if message else "",
                        data=data or {},
                    )
                )
            now = time.monotonic()
            if force or len(self._buffer) >= self.max_batch or now - self._last_flush >= self.flush_interval:
                self._flush_locked()

    def flush(self) -> None:
        with self._lock:
            self._flush_locked()

    def _flush_locked(self) -> None:
        if not self._buffer:
            return
        batch = self._buffer
        self._buffer = []
        self._last_flush = time.monotonic()
        try:
            with self.factory() as session:
                session.add_all(batch)
                session.commit()
        except Exception:
            # Event streaming must never break a benchmark run.
            pass
