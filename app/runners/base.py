from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import httpx


@dataclass
class TrialResult:
    objective_score: float | None = None
    objective_details: dict[str, Any] = field(default_factory=dict)
    tokens: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, Any] = field(default_factory=dict)
    artifact_dir: Path | None = None
    artifact_manifest: dict[str, Any] = field(default_factory=dict)
    harbor_job: str = ""
    error: str = ""


DeltaCallback = Callable[[str, str, dict[str, Any]], None]


def _extract_stream_fields(obj: dict[str, Any]) -> tuple[str, str, dict[str, Any]]:
    content = ""
    reasoning = ""
    meta: dict[str, Any] = {}
    choices = obj.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        choice = choices[0]
        delta = choice.get("delta") or choice.get("message") or {}
        if isinstance(delta, dict):
            c = delta.get("content")
            if isinstance(c, str):
                content = c
            for key in ("reasoning_content", "reasoning", "thinking"):
                r = delta.get(key)
                if isinstance(r, str) and r:
                    reasoning = r
                    break
        if choice.get("finish_reason"):
            meta["finish_reason"] = choice["finish_reason"]
    for key in ("usage", "timings"):
        if isinstance(obj.get(key), dict) and obj[key]:
            meta[key] = obj[key]
    return content, reasoning, meta


def chat_completion(
    base_url: str,
    messages: list[dict[str, Any]],
    *,
    model: str = "local",
    max_tokens: int = 24576,
    temperature: float = 0.0,
    reasoning_effort: str | None = None,
    timeout: float = 7200.0,
    extra: dict[str, Any] | None = None,
    on_event: DeltaCallback | None = None,
    request_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Streaming OpenAI-compatible chat completion.

    Forwards reasoning/content deltas via on_event while still returning the
    accumulated final response and timing/usage metadata.
    """
    request_id = request_id or uuid.uuid4().hex[:12]
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
    }
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    if extra:
        payload.update(extra)

    def emit(kind: str, text: str = "", data: dict[str, Any] | None = None) -> None:
        if on_event is not None:
            on_event(kind, text, {"request_id": request_id, **(data or {})})

    emit("model.request_started", data={"model": model, "stream": True, "path": "/chat/completions"})
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict[str, Any] = {}
    timings: dict[str, Any] = {}
    finish_reason = None
    http_status = 0
    error = ""
    raw_data: dict[str, Any] = {}

    try:
        with httpx.Client(timeout=timeout) as client:
            with client.stream(
                "POST",
                f"{base_url.rstrip('/')}/chat/completions",
                json=payload,
                headers={"accept-encoding": "identity"},
            ) as response:
                http_status = response.status_code
                if response.status_code != 200:
                    text = response.read().decode(errors="replace")
                    error = text[:1000]
                    try:
                        raw_data = json.loads(text)
                    except Exception:
                        raw_data = {"raw_text": text}
                elif "text/event-stream" not in response.headers.get("content-type", "").lower():
                    body = response.read()
                    try:
                        raw_data = json.loads(body)
                    except Exception:
                        raw_data = {}
                    msg = (((raw_data.get("choices") or [{}])[0]).get("message") or {})
                    content = msg.get("content") or ""
                    reasoning = msg.get("reasoning_content") or msg.get("reasoning") or msg.get("thinking") or ""
                    if reasoning:
                        reasoning_parts.append(reasoning)
                        emit("model.reasoning", reasoning)
                    if content:
                        content_parts.append(content)
                        emit("model.content", content)
                    usage = raw_data.get("usage") or {}
                    timings = raw_data.get("timings") or {}
                    finish_reason = ((raw_data.get("choices") or [{}])[0]).get("finish_reason")
                else:
                    data_lines: list[str] = []

                    def handle_event(lines: list[str]) -> None:
                        nonlocal usage, timings, finish_reason, raw_data
                        if not lines:
                            return
                        payload_text = "\n".join(lines).strip()
                        if not payload_text or payload_text == "[DONE]":
                            return
                        try:
                            obj = json.loads(payload_text)
                        except json.JSONDecodeError:
                            return
                        if not isinstance(obj, dict):
                            return
                        raw_data = obj
                        content, reasoning, meta = _extract_stream_fields(obj)
                        if reasoning:
                            reasoning_parts.append(reasoning)
                            emit("model.reasoning", reasoning)
                        if content:
                            content_parts.append(content)
                            emit("model.content", content)
                        if meta.get("usage"):
                            usage = meta["usage"]
                        if meta.get("timings"):
                            timings = meta["timings"]
                        if meta.get("finish_reason"):
                            finish_reason = meta["finish_reason"]

                    for line in response.iter_lines():
                        if line == "":
                            handle_event(data_lines)
                            data_lines = []
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip())
                    handle_event(data_lines)
    except Exception as exc:  # noqa: BLE001
        error = str(exc)[:1000]

    content = "".join(content_parts)
    reasoning_content = "".join(reasoning_parts)
    record = {
        "http": http_status,
        "content": content if content else reasoning_content,
        "reasoning_content": reasoning_content,
        "finish_reason": finish_reason,
        "usage": usage,
        "timings": timings,
        "model": raw_data.get("model") if isinstance(raw_data, dict) else None,
        "request_id": request_id,
    }
    if error:
        record["error"] = error
        emit("model.error", error, {"status": http_status})
    emit(
        "model.request_finished",
        data={
            "status": http_status,
            "usage": usage,
            "timings": timings,
            "content_chars": len(content),
            "reasoning_chars": len(reasoning_content),
            "finish_reason": finish_reason,
            "error": error,
        },
    )
    return record, raw_data if isinstance(raw_data, dict) else {"raw": raw_data}
