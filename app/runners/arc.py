from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from .base import DeltaCallback, TrialResult, chat_completion

OFFICIAL_TEMPLATE = """You are participating in a puzzle solving competition. You are an expert at solving puzzles.

Below is a list of input and output pairs with a pattern. Your goal is to identify the pattern or transformation in the training examples that maps the input to the output, then apply that pattern to the test input to give a final output.

Respond in the format of the training output examples

--Training Examples--
{training_examples}
--End of Training Examples--

--Test Input--
{test_input}
--End of Test Input--

Your response:"""


def build_prompt(task: dict[str, Any], test_idx: int) -> str:
    training_examples = ""
    for i, ex in enumerate(task["train"]):
        training_examples += f"--Example {i}-- \n\n INPUT: \n\n"
        training_examples += json.dumps(ex["input"]) + "\n\n"
        training_examples += "OUTPUT: \n\n"
        training_examples += json.dumps(ex["output"]) + "\n\n"
    test_input_str = json.dumps(task["test"][test_idx]["input"])
    return OFFICIAL_TEMPLATE.format(
        training_examples=training_examples, test_input=test_input_str
    )


def _json_grids(text: str) -> list[list[list[int]]]:
    dec = json.JSONDecoder()
    grids: list[list[list[int]]] = []
    for i, ch in enumerate(text):
        if ch != "[":
            continue
        try:
            obj, _ = dec.raw_decode(text[i:])
        except Exception:
            continue
        if (
            isinstance(obj, list)
            and obj
            and all(
                isinstance(r, list) and r and all(isinstance(c, int) for c in r)
                for r in obj
            )
        ):
            grids.append(obj)
    return grids


def parse_grid(text: str | None) -> list[list[int]] | None:
    if not text:
        return None
    grids = _json_grids(text)
    if grids:
        return grids[-1]
    blocks = re.findall(r"```(?:\w*)?\n(.*?)```", text, flags=re.S)
    for block in reversed(blocks):
        rows = []
        ok = True
        for line in block.strip().splitlines():
            s = line.strip().replace(" ", "")
            if not s:
                continue
            if not re.fullmatch(r"[0-9]+", s):
                ok = False
                break
            rows.append([int(ch) for ch in s])
        if ok and rows:
            return rows
    rows = []
    for line in reversed(text.splitlines()):
        s = line.strip().replace(" ", "")
        if re.fullmatch(r"[0-9]+", s or ""):
            rows.append([int(ch) for ch in s])
        elif rows:
            break
    rows.reverse()
    return rows or None


def score_grid(parsed: list[list[int]] | None, expected: list[list[int]]):
    if parsed is None:
        return False, False, 0.0
    shape_ok = len(parsed) == len(expected) and all(
        len(a) == len(b) for a, b in zip(parsed, expected)
    )
    if not shape_ok:
        return False, False, 0.0
    total = sum(len(r) for r in expected)
    correct = sum(
        1 for a, b in zip(parsed, expected) for x, y in zip(a, b) if x == y
    )
    return parsed == expected, True, (correct / total if total else 0.0)


def run_arc_trial(
    *,
    task_config: dict[str, Any],
    manifest: dict[str, Any],
    model_url: str,
    model: str = "local",
    on_event: DeltaCallback | None = None,
) -> TrialResult:
    arc_task = task_config.get("task")
    if not isinstance(arc_task, dict) or "train" not in arc_task or "test" not in arc_task:
        return TrialResult(error="ARC task config is missing the embedded task JSON")
    max_tokens = int(manifest.get("max_tokens", 24576))
    temperature = float(manifest.get("temperature", 0.0))
    effort = manifest.get("reasoning_effort", "xhigh") or None
    timeout = float(manifest.get("request_timeout_s", 7200))
    extra: dict[str, Any] = {}
    if manifest.get("top_p") is not None:
        extra["top_p"] = manifest["top_p"]
    if manifest.get("top_k") is not None:
        extra["top_k"] = manifest["top_k"]
    if isinstance(manifest.get("chat_template_kwargs"), dict):
        extra["chat_template_kwargs"] = manifest["chat_template_kwargs"]

    details: dict[str, Any] = {"tests": []}
    tokens = {"prompt_tokens": 0, "completion_tokens": 0, "cache_tokens": 0}
    prompt_n = predicted_n = 0
    prompt_ms = predicted_ms = 0.0
    total_wall = 0.0
    errors: list[str] = []
    all_exact = True
    for test_idx, test in enumerate(arc_task["test"]):
        prompt = build_prompt(arc_task, test_idx)
        t0 = time.monotonic()
        try:
            rec, _ = chat_completion(
                model_url,
                [{"role": "user", "content": prompt}],
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                reasoning_effort=effort,
                timeout=timeout,
                extra=extra,
                on_event=on_event,
                request_id=f"arc-{uuid.uuid4().hex[:10]}",
            )
            wall = time.monotonic() - t0
            content = rec.get("content") or ""
            parsed = parse_grid(content)
            exact, shape_ok, cell_acc = score_grid(parsed, test["output"])
            timings = rec.get("timings") or {}
            usage = rec.get("usage") or {}
            pn = timings.get("prompt_n") or usage.get("prompt_tokens") or 0
            dn = timings.get("predicted_n") or usage.get("completion_tokens") or 0
            prompt_n += int(pn)
            predicted_n += int(dn)
            if timings.get("prompt_ms"):
                prompt_ms += float(timings["prompt_ms"])
            if timings.get("predicted_ms"):
                predicted_ms += float(timings["predicted_ms"])
            total_wall += wall
            test_result = {
                "test_idx": test_idx,
                "http": rec.get("http"),
                "wall_s": round(wall, 3),
                "exact": exact,
                "shape_ok": shape_ok,
                "cell_acc": round(cell_acc, 4),
                "parsed": parsed,
                "finish_reason": rec.get("finish_reason"),
                "prompt_n": pn,
                "predicted_n": dn,
                "prompt_ms": timings.get("prompt_ms"),
                "predicted_ms": timings.get("predicted_ms"),
                "content": content,
            }
            if rec.get("error"):
                test_result["error"] = rec["error"]
                errors.append(rec["error"])
            if not exact:
                all_exact = False
            details["tests"].append(test_result)
            tokens["cache_tokens"] += int(
                ((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
            )
        except Exception as exc:  # noqa: BLE001
            total_wall += time.monotonic() - t0
            all_exact = False
            errors.append(str(exc))
            details["tests"].append(
                {"test_idx": test_idx, "exact": False, "error": str(exc)}
            )
    tokens["prompt_tokens"] = prompt_n
    tokens["completion_tokens"] = predicted_n
    details["n_tests"] = len(arc_task["test"])
    details["n_exact"] = sum(1 for t in details["tests"] if t.get("exact"))
    details["cell_acc_mean"] = (
        sum(float(t.get("cell_acc") or 0.0) for t in details["tests"])
        / max(1, len(details["tests"]))
    )
    details["errors"] = errors[:5]
    metrics = {
        "wall_s": round(total_wall, 3),
        "prefill_tps": (1000.0 * prompt_n / prompt_ms) if prompt_ms else None,
        "decode_tps": (1000.0 * predicted_n / predicted_ms) if predicted_ms else None,
        "prompt_tokens": prompt_n,
        "completion_tokens": predicted_n,
    }
    return TrialResult(
        objective_score=1.0 if all_exact else 0.0,
        objective_details=details,
        tokens=tokens,
        metrics=metrics,
        error="",
    )
