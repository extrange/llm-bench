from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _bool_env(name: str, default: bool) -> bool:
    value = _env(name)
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "llm-bench"
    database_url: str = "sqlite:///./data/llm-bench.db"
    data_dir: Path = Path("./data")
    atlas_url: str = ""
    atlas_token: str = ""
    atlas_mode: str = "real"
    model_url: str = ""
    internal_url: str = "https://llm-bench.internal.nicholaslyz.com"
    artifact_base_url: str = ""
    deepseek_api_key: str = ""
    hf_token: str = ""
    bench_image: str = "llm-bench:local"
    playwright_image: str = "mcr.microsoft.com/playwright/mcp:latest"
    harbor_bin: str = "harbor"
    harbor_agent_version: str = "0.85.1"
    task_image: str = "node:24-bookworm"
    simulate_runs: bool = False
    arc_data_dir: Path = Path("/data/arc-agi-2/evaluation")
    harbor_jobs_dir: Path | None = None
    harbor_timeout_seconds: int = 7200
    capture_screenshots: bool = True
    worker_poll_seconds: float = 2.0

    @property
    def runs_dir(self) -> Path:
        return self.data_dir / "runs"

    @property
    def submissions_dir(self) -> Path:
        return self.data_dir / "submissions"

    @property
    def harbor_dir(self) -> Path:
        return self.data_dir / "harbor"

    @property
    def jobs_dir(self) -> Path:
        if self.harbor_jobs_dir is not None:
            return self.harbor_jobs_dir
        return self.data_dir / "harbor-jobs"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    data_dir = Path(_env("LLM_BENCH_DATA_DIR", "./data")).resolve()
    db_url = _env("LLM_BENCH_DATABASE_URL", "")
    if not db_url:
        db_url = f"sqlite:///{data_dir / 'llm-bench.db'}"
    return Settings(
        database_url=db_url,
        data_dir=data_dir,
        atlas_url=_env("LLM_BENCH_ATLAS_URL", "").rstrip("/"),
        atlas_token=_env("LLM_BENCH_ATLAS_TOKEN", ""),
        atlas_mode=_env("LLM_BENCH_ATLAS_MODE", "real").lower(),
        model_url=_env("LLM_BENCH_MODEL_URL", "").rstrip("/"),
        internal_url=_env("LLM_BENCH_INTERNAL_URL", "https://llm-bench.internal.nicholaslyz.com").rstrip("/"),
        artifact_base_url=_env("LLM_BENCH_ARTIFACT_BASE_URL", "").rstrip("/"),
        deepseek_api_key=_env("DEEPSEEK_API_KEY", ""),
        hf_token=_env("HF_TOKEN", ""),
        bench_image=_env("LLM_BENCH_IMAGE", "llm-bench:local"),
        playwright_image=_env(
            "LLM_BENCH_PLAYWRIGHT_MCP_IMAGE",
            "mcr.microsoft.com/playwright/mcp:latest",
        ),
        harbor_bin=_env("LLM_BENCH_HARBOR_BIN", "harbor"),
        harbor_agent_version=_env("LLM_BENCH_HARBOR_AGENT_VERSION", "0.85.1"),
        task_image=_env("LLM_BENCH_TASK_IMAGE", "node:24-bookworm"),
        simulate_runs=_bool_env("LLM_BENCH_SIMULATE_RUNS", False),
        arc_data_dir=Path(
            _env("LLM_BENCH_ARC_DATA_DIR", "/data/arc-agi-2/evaluation")
        ),
        harbor_jobs_dir=(
            Path(_env("LLM_BENCH_HARBOR_JOBS_DIR"))
            if _env("LLM_BENCH_HARBOR_JOBS_DIR")
            else None
        ),
        harbor_timeout_seconds=int(_env("LLM_BENCH_HARBOR_TIMEOUT", "7200")),
        capture_screenshots=_bool_env("LLM_BENCH_CAPTURE_SCREENSHOTS", True),
        worker_poll_seconds=float(_env("LLM_BENCH_WORKER_POLL", "2.0")),
    )
