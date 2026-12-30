from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..config import Settings
from .base import TrialResult

SITE_CONTRACT = """

## Deliverable

You are working in an empty project workspace at `/workspace`.
Build the requested website as a static, client-side site.

- Put the production build in `/workspace/dist`, with `index.html` at its root.
- The final site in `/workspace/dist` must be fully self-contained and work with
  external network access disabled: bundle CSS, JavaScript, fonts, images and
  data locally. Do not depend on CDNs or remote URLs at runtime.
- You may install packages and use the internet while building and testing.
- Use the browser tools to inspect and test your work before finishing.
- Put all source files in `/workspace` so the project can be rebuilt.
"""


def _toml_string(value: str) -> str:
    return json.dumps(value)


def _task_dir(settings: Settings, suite_id: int, suite_version: int, slug: str) -> Path:
    safe = "".join(c if c.isalnum() or c in "-_" else "-" for c in slug)
    return settings.harbor_dir / "tasks" / f"suite-{suite_id}-v{suite_version}" / safe


def prepare_task_dir(
    settings: Settings,
    *,
    suite_id: int,
    suite_name: str,
    suite_version: int,
    task_slug: str,
    task_prompt: str,
    task_config: dict[str, Any],
) -> Path:
    """Create a Harbor task directory for a from-scratch static web task."""
    root = _task_dir(settings, suite_id, suite_version, task_slug)
    if root.exists():
        shutil.rmtree(root)
    (root / "environment").mkdir(parents=True)
    (root / "tests").mkdir(parents=True)

    (root / "instruction.md").write_text(task_prompt.strip() + SITE_CONTRACT, encoding="utf-8")

    task_timeout = int(task_config.get("timeout_seconds", 1800))
    build_timeout = int(task_config.get("build_timeout_seconds", 1800))
    task_image = settings.task_image

    dockerfile = f"""FROM {task_image}
RUN apt-get update && apt-get install -y --no-install-recommends \\
    python3 python3-pip python3-venv git curl ca-certificates build-essential \\
    && rm -rf /var/lib/apt/lists/*
RUN mkdir -p /workspace/dist
WORKDIR /workspace
"""
    (root / "environment" / "Dockerfile").write_text(dockerfile, encoding="utf-8")

    compose = f"""services:
  main:
    depends_on:
      model-relay:
        condition: service_healthy
      search-mcp:
        condition: service_healthy
      browser:
        condition: service_healthy
  model-relay:
    image: ${{LLM_BENCH_IMAGE:-{settings.bench_image}}}
    command: ["python", "-m", "app.model_proxy"]
    environment:
      MODEL_PROXY_UPSTREAM: ${{MODEL_UPSTREAM_URL}}
      MODEL_PROXY_INGEST_URL: ${{MODEL_PROXY_INGEST_URL:-}}
      MODEL_PROXY_REASONING_MODE: ${{LLM_BENCH_REASONING_MODE:-}}
      MODEL_PROXY_REASONING_VALUE: ${{LLM_BENCH_REASONING_VALUE:-}}
    expose:
      - "8080"
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health')"]
      interval: 2s
      timeout: 3s
      retries: 30
      start_period: 2s
  search-mcp:
    image: ${{LLM_BENCH_IMAGE:-{settings.bench_image}}}
    command: ["python", "-m", "app.mcp_search"]
    environment:
      DEEPSEEK_API_KEY: ${{DEEPSEEK_API_KEY}}
    expose:
      - "8000"
    healthcheck:
      test: ["CMD", "python", "-c", "import socket; s=socket.create_connection(('127.0.0.1',8000),2); s.close()"]
      interval: 2s
      timeout: 3s
      retries: 30
      start_period: 2s
  browser:
    image: ${{LLM_BENCH_PLAYWRIGHT_MCP_IMAGE:-{settings.playwright_image}}}
    init: true
    working_dir: /app
    entrypoint: ["node", "cli.js"]
    command: ["--headless", "--browser", "chromium", "--no-sandbox", "--host", "0.0.0.0", "--port", "8931", "--allowed-hosts", "*"]
    expose:
      - "8931"
    healthcheck:
      test: ["CMD", "node", "-e", "fetch('http://127.0.0.1:8931/mcp').then(r=>process.exit(r.status<500?0:1)).catch(()=>process.exit(1))"]
      interval: 2s
      timeout: 3s
      retries: 30
      start_period: 3s
"""
    (root / "environment" / "docker-compose.yaml").write_text(compose, encoding="utf-8")

    test_script = task_config.get("test_script")
    if not test_script:
        test_script = """#!/usr/bin/env bash
set -euo pipefail
mkdir -p /logs/verifier
echo 1 > /logs/verifier/reward.txt
"""
    (root / "tests" / "test.sh").write_text(test_script, encoding="utf-8")
    os.chmod(root / "tests" / "test.sh", 0o755)

    safe_slug = "".join(c if c.isalnum() or c in "-_" else "-" for c in task_slug)
    task_name = f"llm-bench/{suite_name}-v{suite_version}-{safe_slug}"
    task_toml = f"""artifacts = [
  {{ source = "/workspace/dist", destination = "site" }},
]

[task]
name = {_toml_string(task_name)}
version = "1"
description = "llm-bench from-scratch static web task"

[verifier]
environment_mode = "shared"
timeout_sec = 300.0

[agent]
timeout_sec = {float(task_timeout)}

[environment]
build_timeout_sec = {float(build_timeout)}
cpus = {int(task_config.get("cpus", 2))}
memory_mb = {int(task_config.get("memory_mb", 4096))}
storage_mb = {int(task_config.get("storage_mb", 20480))}

[[environment.mcp_servers]]
name = "search"
transport = "streamable-http"
url = "http://search-mcp:8000/mcp"

[[environment.mcp_servers]]
name = "browser"
transport = "streamable-http"
url = "http://browser:8931/mcp"
"""
    (root / "task.toml").write_text(task_toml, encoding="utf-8")
    return root


def run_harbor_trial(
    settings: Settings,
    *,
    task_dir: Path,
    run_id: int,
    trial_id: int,
    attempt_index: int,
    suite_manifest: dict[str, Any],
    task_config: dict[str, Any],
    model_event_ingest_url: str = "",
    reasoning: dict[str, Any] | None = None,
) -> TrialResult:
    job_name = f"llm-bench-r{run_id}-t{trial_id}-a{attempt_index}-{int(time.time())}"
    reasoning_value = (reasoning or {}).get("value") or task_config.get(
        "reasoning_effort", suite_manifest.get("reasoning_effort", "high")
    )
    job_config = {
        "job_name": job_name,
        "jobs_dir": str(settings.jobs_dir),
        "n_samples": 1,
        "n_concurrent_trials": 1,
        "quiet": True,
        "agents": [
            {
                "name": "pi",
                "model_name": "openai/local",
                "base_url": "http://model-relay:8080/v1",
                "model_api_key_name": "OPENAI_API_KEY",
                "model_api_format": "openai_chat_completions",
                "kwargs": {
                    "model_api": "openai-completions",
                    "version": settings.harbor_agent_version,
                    "reasoning_effort": reasoning_value,
                    "max_turns": int(
                        task_config.get("max_turns", suite_manifest.get("max_turns", 120))
                    ),
                    "max_output_tokens": int(
                        task_config.get(
                            "max_output_tokens", suite_manifest.get("max_output_tokens", 32768)
                        )
                    ),
                    "context_window": int(
                        task_config.get(
                            "context_window", suite_manifest.get("context_window", 131072)
                        )
                    ),
                },
                "env": {"OPENAI_API_KEY": "local"},
            }
        ],
        "tasks": [{"path": str(task_dir)}],
    }
    config_path = settings.harbor_dir / "jobs" / f"{job_name}.json"
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(job_config, indent=2), encoding="utf-8")

    env = os.environ.copy()
    env["DEEPSEEK_API_KEY"] = settings.deepseek_api_key
    env["MODEL_UPSTREAM_URL"] = settings.model_url
    env["LLM_BENCH_IMAGE"] = settings.bench_image
    env["LLM_BENCH_PLAYWRIGHT_MCP_IMAGE"] = settings.playwright_image
    env["MODEL_PROXY_INGEST_URL"] = model_event_ingest_url
    if reasoning and reasoning.get("value"):
        env["LLM_BENCH_REASONING_MODE"] = str(reasoning.get("mode") or "")
        env["LLM_BENCH_REASONING_VALUE"] = str(reasoning.get("value"))
    else:
        env["LLM_BENCH_REASONING_MODE"] = ""
        env["LLM_BENCH_REASONING_VALUE"] = ""

    log_path = settings.harbor_dir / "jobs" / f"{job_name}.log"
    started = time.monotonic()
    with open(log_path, "w", encoding="utf-8") as log_file:
        try:
            proc = subprocess.run(
                [settings.harbor_bin, "run", "-c", str(config_path), "--yes"],
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                timeout=settings.harbor_timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return TrialResult(
                harbor_job=job_name,
                error=f"Harbor job timed out after {settings.harbor_timeout_seconds}s",
                metrics={"wall_s": round(time.monotonic() - started, 3)},
            )
        except FileNotFoundError as exc:
            return TrialResult(harbor_job=job_name, error=f"harbor not found: {exc}")
    duration = time.monotonic() - started

    job_dir = settings.jobs_dir / job_name
    result_path = job_dir / "result.json"
    if not result_path.exists():
        tail = ""
        try:
            tail = log_path.read_text(encoding="utf-8")[-2000:]
        except OSError:
            pass
        return TrialResult(
            harbor_job=job_name,
            error=f"Harbor produced no result.json (exit {proc.returncode}). {tail}",
            metrics={"wall_s": round(duration, 3)},
        )
    job_result = json.loads(result_path.read_text(encoding="utf-8"))
    trial_dirs = sorted(
        p for p in job_dir.iterdir() if p.is_dir() and (p / "result.json").exists()
    )
    if not trial_dirs:
        return TrialResult(
            harbor_job=job_name,
            error="Harbor job has no trial result directory",
            metrics={"wall_s": round(duration, 3)},
        )
    trial_dir = trial_dirs[0]
    trial_result = json.loads((trial_dir / "result.json").read_text(encoding="utf-8"))
    site_src = trial_dir / "artifacts" / "site"
    if not (site_src / "index.html").exists():
        # Harbor may store artifacts under a different destination depending
        # on version; try the common original-source layout.
        alt = trial_dir / "artifacts" / "workspace" / "dist"
        if (alt / "index.html").exists():
            site_src = alt
    rewards = (trial_result.get("verifier_result") or {}).get("rewards") or {}
    reward = None
    if isinstance(rewards, dict) and rewards:
        reward = next(iter(rewards.values()))
    tokens = {}
    agent_result = trial_result.get("agent_result") or {}
    for key in ("n_input_tokens", "n_output_tokens", "n_cache_tokens", "cost_usd"):
        if agent_result.get(key) is not None:
            tokens[key] = agent_result[key]
    exception = trial_result.get("exception_info")
    error = ""
    if exception:
        error = str(exception)[:2000]
    artifact_dir = site_src if (site_src / "index.html").exists() else None
    return TrialResult(
        objective_score=float(reward) if isinstance(reward, (int, float)) else None,
        objective_details={
            "source": "harbor",
            "reward": rewards,
            "verifier_environment_mode": trial_result.get("verifier_environment_mode"),
            "agent_info": trial_result.get("agent_info"),
        },
        tokens=tokens,
        metrics={"wall_s": round(duration, 3)},
        artifact_dir=artifact_dir,
        artifact_manifest={"harbor_job": job_name, "trial_name": trial_result.get("trial_name")},
        harbor_job=job_name,
        error=error,
    )
