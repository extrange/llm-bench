from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(20), default="rater")  # admin | rater
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Recipe(Base):
    __tablename__ = "recipes"
    __table_args__ = (UniqueConstraint("name", name="uq_recipe_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True)
    engine: Mapped[str] = mapped_column(String(40))  # basalt | llama_cpp
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    description: Mapped[str] = mapped_column(Text, default="")
    reasoning_effort: Mapped[str] = mapped_column(String(40), default="max")
    # Flattened model metadata owned directly by the recipe.
    family: Mapped[str] = mapped_column(String(200), default="")
    format: Mapped[str] = mapped_column(String(40), default="")
    quant: Mapped[str] = mapped_column(String(100), default="")
    source_url: Mapped[str] = mapped_column(Text, default="")
    source_revision: Mapped[str] = mapped_column(String(200), default="")
    file_path: Mapped[str] = mapped_column(Text, default="")
    file_hash: Mapped[str] = mapped_column(String(200), default="")
    file_size_bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    params_total_b: Mapped[float | None] = mapped_column(Float, nullable=True)
    params_active_b: Mapped[float | None] = mapped_column(Float, nullable=True)
    bpw: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    measurements: Mapped[list["RecipeMeasurement"]] = relationship(
        back_populates="recipe", cascade="all, delete-orphan"
    )

    @property
    def label(self) -> str:
        return self.name


class RecipeMeasurement(Base):
    __tablename__ = "recipe_measurements"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40), default="profile")  # max_context | profile
    label: Mapped[str] = mapped_column(String(160), default="")
    configured_max_context: Mapped[int | None] = mapped_column(Integer, nullable=True)
    tested: Mapped[bool] = mapped_column(Boolean, default=True)
    baseline_vram_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    peak_vram_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    host_ram_peak_mb: Mapped[float | None] = mapped_column(Float, nullable=True)
    prefill_tps: Mapped[float | None] = mapped_column(Float, nullable=True)
    decode_tps: Mapped[float | None] = mapped_column(Float, nullable=True)
    load_time_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    raw: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    recipe: Mapped[Recipe] = relationship(back_populates="measurements")


class Suite(Base):
    __tablename__ = "suites"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_suite_name_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    version: Mapped[int] = mapped_column(Integer, default=1)
    version_label: Mapped[str] = mapped_column(String(40), default="")
    is_current: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    runner_type: Mapped[str] = mapped_column(String(40))  # arc | agentic | simulated | mixed
    description: Mapped[str] = mapped_column(Text, default="")
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    task_links: Mapped[list["SuiteTask"]] = relationship(
        back_populates="suite",
        cascade="all, delete-orphan",
        order_by="SuiteTask.position",
    )

    @property
    def tasks(self) -> list["Task"]:
        return [link.task for link in self.task_links if link.task is not None]

    @property
    def label(self) -> str:
        return self.version_label or f"{self.name} v{self.version}"


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (UniqueConstraint("task_key", "revision", name="uq_task_key_revision"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    task_key: Mapped[str] = mapped_column(String(160), index=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    slug: Mapped[str] = mapped_column(String(160))
    name: Mapped[str] = mapped_column(String(240), default="")
    prompt: Mapped[str] = mapped_column(Text, default="")
    runner_type: Mapped[str] = mapped_column(String(40), default="agentic")
    config: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SuiteTask(Base):
    __tablename__ = "suite_tasks"

    suite_id: Mapped[int] = mapped_column(
        ForeignKey("suites.id", ondelete="CASCADE"), primary_key=True
    )
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)

    suite: Mapped[Suite] = relationship(back_populates="task_links")
    task: Mapped[Task] = relationship()


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), index=True)
    suite_id: Mapped[int] = mapped_column(ForeignKey("suites.id"), index=True)
    harness_version: Mapped[str] = mapped_column(String(200), default="")
    trials_per_task: Mapped[int] = mapped_column(Integer, default=3)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    atlas_state: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    reuse_existing: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    recipe: Mapped[Recipe] = relationship()
    suite: Mapped[Suite] = relationship()
    trials: Mapped[list["Trial"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )
    reused_links: Mapped[list["RunReusedTrial"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class Trial(Base):
    __tablename__ = "trials"
    __table_args__ = (
        UniqueConstraint("run_id", "task_id", "attempt_index", name="uq_trial_attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), index=True)
    attempt_index: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(30), default="pending")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    error: Mapped[str] = mapped_column(Text, default="")
    tokens: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    objective_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    objective_details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    harbor_job: Mapped[str] = mapped_column(String(300), default="")

    run: Mapped[Run] = relationship(back_populates="trials")
    task: Mapped[Task] = relationship()
    submission: Mapped["Submission | None"] = relationship(
        back_populates="trial", uselist=False, cascade="all, delete-orphan"
    )


class RunReusedTrial(Base):
    __tablename__ = "run_reused_trials"

    run_id: Mapped[int] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True
    )
    trial_id: Mapped[int] = mapped_column(
        ForeignKey("trials.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    run: Mapped[Run] = relationship(back_populates="reused_links")
    trial: Mapped[Trial] = relationship()


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    trial_id: Mapped[int] = mapped_column(ForeignKey("trials.id"), unique=True)
    tenant_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    entry_path: Mapped[str] = mapped_column(String(300), default="index.html")
    manifest: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    trial: Mapped[Trial] = relationship(back_populates="submission")


class Rating(Base):
    __tablename__ = "ratings"

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("tasks.id"), index=True)
    left_submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"))
    right_submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"))
    rater_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    outcome: Mapped[str] = mapped_column(String(20))  # left | right | tie | both_bad
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    reveal: Mapped[bool] = mapped_column(Boolean, default=False)

    task: Mapped[Task] = relationship()
    left_submission: Mapped[Submission] = relationship(foreign_keys=[left_submission_id])
    right_submission: Mapped[Submission] = relationship(foreign_keys=[right_submission_id])
    rater: Mapped[User] = relationship()


class MeasurementJob(Base):
    __tablename__ = "measurement_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipe_id: Mapped[int] = mapped_column(ForeignKey("recipes.id"), index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued", index=True)
    kind: Mapped[str] = mapped_column(String(40), default="max_context")
    label: Mapped[str] = mapped_column(String(160), default="")
    settings: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    recipe: Mapped[Recipe] = relationship()


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    trial_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    source: Mapped[str] = mapped_column(String(40), default="system", index=True)
    kind: Mapped[str] = mapped_column(String(80), default="", index=True)
    request_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    level: Mapped[str] = mapped_column(String(20), default="info")
    message: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class TrialIngestToken(Base):
    __tablename__ = "trial_ingest_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    trial_id: Mapped[int] = mapped_column(ForeignKey("trials.id"), unique=True, index=True)
    token: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
