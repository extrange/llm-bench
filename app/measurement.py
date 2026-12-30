from __future__ import annotations

import json
import secrets
import string
import time
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx

from .atlas import Atlas, extract_max_context
from .reasoning import merge_request_fields, request_fields, resolve_max_effort

MAX_DECODE_TOKENS = 10000
DEFAULT_PROFILE_SETTINGS: dict[str, Any] = {"prompt_tokens": 8192, "max_tokens": 10000}
# Fixed ARC-AGI-2 evaluation puzzle used for every decode-throughput probe.
DECODE_ARC_TASK_SLUG = "e8686506"
BUNDLED_ARC_DIR = Path(__file__).resolve().parent.parent / "seed" / "arc-agi-2" / "evaluation"

# Ask for a thorough solution so the model has room to generate a long answer
# instead of stopping at a grid-only response.
DECODE_ARC_INSTRUCTION = (
    "Solve this puzzle. Before giving the final test output, work through every "
    "training example in exhaustive detail: describe the grids, test and discard "
    "alternative hypotheses, and verify the final transformation carefully. "
    "Do not rush; write a long, complete analysis before your final answer."
)


def _gpu_mem(status: dict[str, Any]) -> float | None:
    gpu = status.get("gpu") or {}
    value = gpu.get("memory_used_mb")
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _host_used_mb(status: dict[str, Any]) -> float | None:
    mem = status.get("memory") or {}
    try:
        total = float(mem.get("mem_total_kb"))
        available = float(mem.get("mem_available_kb"))
        return (total - available) / 1024.0
    except (TypeError, ValueError):
        return None


def _random_prefix(prompt_tokens: int) -> str:
    """Generate random characters so prompt-cache reuse cannot skew prefill."""
    alphabet = string.ascii_letters + string.digits
    length = max(1, int(prompt_tokens) * 2)
    return "".join(secrets.choice(alphabet) for _ in range(length))


@lru_cache(maxsize=1)
def _decode_arc_prompt() -> str:
    from .runners.arc import build_prompt

    path = BUNDLED_ARC_DIR / f"{DECODE_ARC_TASK_SLUG}.json"
    task = json.loads(path.read_text(encoding="utf-8"))
    return f"{build_prompt(task, 0)}\n\n{DECODE_ARC_INSTRUCTION}"


def _post_chat(model_url: str, body: dict[str, Any], timeout: float = 3600.0) -> tuple[dict[str, Any], float]:
    t0 = time.monotonic()
    with httpx.Client(timeout=timeout) as client:
        resp = client.post(f"{model_url.rstrip('/')}/chat/completions", json=body)
    wall = time.monotonic() - t0
    resp.raise_for_status()
    return resp.json(), wall


def _prefill_probe(model_url: str, prompt_tokens: int, reasoning_fields: dict[str, Any] | None = None) -> tuple[float | None, dict[str, Any]]:
    content = f"{_random_prefix(prompt_tokens)}\n\nReply with OK."
    body = {
        "model": "local",
        "messages": [{"role": "user", "content": content}],
        "max_tokens": 1,
        "temperature": 0,
        "stream": False,
    }
    if reasoning_fields:
        merge_request_fields(body, reasoning_fields)
    data, wall = _post_chat(model_url, body)
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    prompt_n = timings.get("prompt_n") or usage.get("prompt_tokens")
    prompt_ms = timings.get("prompt_ms")
    prefill_tps = None
    if prompt_n and prompt_ms:
        prefill_tps = 1000.0 * float(prompt_n) / float(prompt_ms)
    elif prompt_n and wall > 0:
        prefill_tps = float(prompt_n) / wall
    info = {
        "wall_s": wall,
        "usage": usage,
        "timings": timings,
        "prompt_chars": len(content),
        "prompt_n": prompt_n,
    }
    return prefill_tps, info


def _decode_probe(
    model_url: str,
    target_tokens: int,
    reasoning_fields: dict[str, Any] | None = None,
) -> tuple[float | None, dict[str, Any]]:
    target = max(1, min(int(target_tokens), MAX_DECODE_TOKENS))
    body = {
        "model": "local",
        "messages": [{"role": "user", "content": _decode_arc_prompt()}],
        "max_tokens": target,
        "temperature": 0,
        "stream": False,
    }
    if reasoning_fields:
        merge_request_fields(body, reasoning_fields)
    data, wall = _post_chat(model_url, body)
    usage = data.get("usage") or {}
    timings = data.get("timings") or {}
    choice = (data.get("choices") or [{}])[0]
    predicted_n = timings.get("predicted_n") or usage.get("completion_tokens") or 0
    predicted_n = int(predicted_n or 0)
    predicted_ms = timings.get("predicted_ms")
    decode_tps = None
    if predicted_n and predicted_ms:
        decode_tps = 1000.0 * float(predicted_n) / float(predicted_ms)
    elif predicted_n and wall > 0:
        decode_tps = float(predicted_n) / wall
    info = {
        "wall_s": wall,
        "decode_tokens": predicted_n,
        "max_tokens_requested": target,
        "finish_reason": choice.get("finish_reason"),
        "usage": usage,
        "timings": timings,
        "arc_task": DECODE_ARC_TASK_SLUG,
    }
    return decode_tps, info


def measure_recipe(
    atlas: Atlas,
    model_url: str,
    engine: str,
    payload: dict[str, Any],
    recipe_id: int,
    kind: str = "max_context",
    label: str = "max-context",
    profile: dict[str, Any] | None = None,
    *,
    apply: bool = True,
    baseline_vram_mb: float | None = None,
    load_time_s: float | None = None,
) -> dict[str, Any]:
    """Apply a recipe, capture memory/throughput, and leave the model loaded.

    Pass apply=False to reuse a model already loaded by a preceding
    measurement. The caller is responsible for restoring/stopping atlas
    afterwards.
    """
    profile = profile or {}
    max_ctx = extract_max_context(engine, payload)
    if apply:
        before = atlas.status()
        baseline = _gpu_mem(before)
        start = time.monotonic()
        atlas.apply(recipe_id, engine, payload)
        status = atlas.wait_ready(timeout_s=300)
        load_time = time.monotonic() - start
    else:
        status = atlas.status()
        baseline = baseline_vram_mb if baseline_vram_mb is not None else _gpu_mem(status)
        load_time = load_time_s if load_time_s is not None else 0.0
    after = status
    peak = _gpu_mem(after)
    host_peak = _host_used_mb(after)

    prefill_tps = None
    decode_tps = None
    request_info: dict[str, Any] = {}
    # Only the profile measurement is a throughput benchmark; max-context is
    # a memory/load capture at the configured context.
    if kind == "profile" and model_url and after.get("model_ready"):
        prompt_tokens = int(profile.get("prompt_tokens", 8192))
        requested_max_tokens = int(profile.get("max_tokens", MAX_DECODE_TOKENS))
        resolved = resolve_max_effort(engine, model_url)
        reasoning_fields = request_fields(resolved)
        request_info["reasoning"] = resolved
        try:
            prefill_tps, prefill_info = _prefill_probe(model_url, prompt_tokens, reasoning_fields)
            request_info["prefill"] = prefill_info
        except Exception as exc:  # noqa: BLE001
            request_info["prefill"] = {"error": str(exc)}
        try:
            decode_tps, decode_info = _decode_probe(model_url, requested_max_tokens, reasoning_fields)
            request_info["decode"] = decode_info
        except Exception as exc:  # noqa: BLE001
            request_info["decode"] = {"error": str(exc)}
        try:
            status2 = atlas.status()
            mem2 = _gpu_mem(status2)
            if mem2 is not None:
                peak = max(peak or 0.0, mem2)
            host2 = _host_used_mb(status2)
            if host2 is not None:
                host_peak = max(host_peak or 0.0, host2)
        except Exception:
            pass

    tested = True
    if kind == "max_context" and not profile.get("stress_max_context", False):
        # VRAM after loading at the configured max context (e.g. Basalt's
        # max-context or llama.cpp's ctx-size allocation) without attempting
        # to fill the full context with a synthetic prompt.
        notes = "VRAM/load captured after loading at the configured context; no max-context stress prompt."
    elif kind == "profile":
        notes = (
            f"Profile throughput probe: random-character prefill; fixed ARC-AGI-2 "
            f"puzzle {DECODE_ARC_TASK_SLUG} for decode (at most {MAX_DECODE_TOKENS} output tokens; actual generated tokens recorded)."
        )
    else:
        notes = ""
    return {
        "kind": kind,
        "label": label,
        "configured_max_context": max_ctx,
        "tested": tested,
        "baseline_vram_mb": baseline,
        "peak_vram_mb": peak,
        "host_ram_peak_mb": host_peak,
        "prefill_tps": prefill_tps,
        "decode_tps": decode_tps,
        "load_time_s": load_time,
        "notes": notes,
        "raw": {
            "profile": profile,
            "request": request_info,
            "status": status,
            "decode_arc_task": DECODE_ARC_TASK_SLUG,
        },
    }
