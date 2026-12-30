from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx
import uvicorn

from .reasoning import merge_request_fields
from fastapi import FastAPI, Request, Response
from fastapi.responses import StreamingResponse

UPSTREAM = os.getenv("MODEL_PROXY_UPSTREAM", "").rstrip("/")
INGEST_URL = os.getenv("MODEL_PROXY_INGEST_URL", "").strip()
REASONING_MODE = os.getenv("MODEL_PROXY_REASONING_MODE", "").strip()
REASONING_VALUE = os.getenv("MODEL_PROXY_REASONING_VALUE", "").strip()
TIMEOUT = httpx.Timeout(connect=10.0, read=None, write=60.0, pool=10.0)
LOGGED_PATH_SUFFIXES = ("/chat/completions", "/completions", "/responses")


class Reporter:
    """Best-effort async batcher that posts generation chunks to the app."""

    def __init__(self, url: str):
        self.url = url
        self.queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=5000)
        self.task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self.task is None and self.url:
            self.task = asyncio.create_task(self._run())

    def add(self, event: dict[str, Any]) -> None:
        if not self.url:
            return
        self.start()
        try:
            self.queue.put_nowait(event)
        except asyncio.QueueFull:
            pass

    async def close(self) -> None:
        if not self.url:
            return
        if self.task is None:
            return
        try:
            await self.queue.put(None)
            await asyncio.wait_for(self.task, timeout=5.0)
        except Exception:
            self.task.cancel()
        self.task = None

    async def _run(self) -> None:
        async with httpx.AsyncClient(timeout=3.0) as client:
            while True:
                item = await self.queue.get()
                if item is None:
                    break
                batch = [item]
                deadline = time.monotonic() + 0.12
                done = False
                while len(batch) < 40:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        nxt = await asyncio.wait_for(self.queue.get(), remaining)
                    except asyncio.TimeoutError:
                        break
                    if nxt is None:
                        done = True
                        break
                    batch.append(nxt)
                coalesced: list[dict[str, Any]] = []
                for ev in batch:
                    if (
                        ev.get("kind") in {"model.reasoning", "model.content", "model.tool_call"}
                        and coalesced
                        and coalesced[-1].get("kind") == ev.get("kind")
                        and coalesced[-1].get("request_id") == ev.get("request_id")
                        and isinstance(ev.get("text"), str)
                    ):
                        merged = dict(coalesced[-1])
                        merged["text"] = str(merged.get("text", "")) + ev["text"]
                        coalesced[-1] = merged
                    else:
                        coalesced.append(ev)
                try:
                    await client.post(self.url, json={"events": coalesced})
                except Exception:
                    pass
                if done:
                    break
            # Drain any remaining queued items on shutdown.
            while not self.queue.empty():
                nxt = self.queue.get_nowait()
                if nxt is None:
                    continue
                try:
                    await client.post(self.url, json={"events": [nxt]})
                except Exception:
                    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not UPSTREAM:
        raise RuntimeError("MODEL_PROXY_UPSTREAM is required")
    app.state.client = httpx.AsyncClient(timeout=TIMEOUT)
    try:
        yield
    finally:
        await app.state.client.aclose()


app = FastAPI(title="llm-bench model relay", lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


def _extract_chunk(obj: dict[str, Any]) -> dict[str, Any]:
    """Extract text/reasoning/tool/usage fields from an OpenAI-ish chunk."""
    out: dict[str, Any] = {}
    choices = obj.get("choices")
    if isinstance(choices, list) and choices:
        choice = choices[0] if isinstance(choices[0], dict) else {}
        delta = choice.get("delta") or choice.get("message") or {}
        if isinstance(delta, dict):
            content = delta.get("content")
            if isinstance(content, str) and content:
                out["content"] = content
            for field in ("reasoning_content", "reasoning", "thinking"):
                value = delta.get(field)
                if isinstance(value, str) and value:
                    out["reasoning"] = value
                    break
            tools = delta.get("tool_calls")
            if isinstance(tools, list) and tools:
                parts = []
                for tc in tools:
                    if not isinstance(tc, dict):
                        continue
                    fn = tc.get("function") or {}
                    name = fn.get("name")
                    args = fn.get("arguments")
                    if name:
                        parts.append(f"[tool] {name}")
                    if isinstance(args, str) and args:
                        parts.append(args)
                if parts:
                    out["tool"] = " ".join(parts)
        finish = choice.get("finish_reason")
        if finish:
            out["finish_reason"] = finish
    for key in ("usage", "timings"):
        if isinstance(obj.get(key), dict) and obj[key]:
            out[key] = obj[key]
    return out


def _record_chunk(reporter: Reporter | None, request_id: str, chunk: dict[str, Any]) -> None:
    if reporter is None:
        return
    if chunk.get("reasoning"):
        reporter.add({"kind": "model.reasoning", "request_id": request_id, "text": chunk["reasoning"]})
    if chunk.get("content"):
        reporter.add({"kind": "model.content", "request_id": request_id, "text": chunk["content"]})
    if chunk.get("tool"):
        reporter.add({"kind": "model.tool_call", "request_id": request_id, "text": chunk["tool"]})


async def _consume_sse(
    upstream_resp: httpx.Response,
    reporter: Reporter | None,
    request_id: str,
) -> AsyncIterator[bytes]:
    decoder = __import__("codecs").getincrementaldecoder("utf-8")(errors="replace")
    buffer = ""
    finish: dict[str, Any] = {}
    try:
        async for raw in upstream_resp.aiter_bytes():
            yield raw
            buffer += decoder.decode(raw)
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.rstrip("\r")
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    continue
                try:
                    obj = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if not isinstance(obj, dict):
                    continue
                chunk = _extract_chunk(obj)
                _record_chunk(reporter, request_id, chunk)
                for key in ("usage", "timings", "finish_reason"):
                    if chunk.get(key):
                        finish[key] = chunk[key]
        buffer += decoder.decode(b"", final=True)
        if buffer.strip():
            line = buffer.strip().rstrip("\r")
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and payload != "[DONE]":
                    try:
                        obj = json.loads(payload)
                        chunk = _extract_chunk(obj) if isinstance(obj, dict) else {}
                        _record_chunk(reporter, request_id, chunk)
                        for key in ("usage", "timings", "finish_reason"):
                            if chunk.get(key):
                                finish[key] = chunk[key]
                    except json.JSONDecodeError:
                        pass
    finally:
        if reporter is not None:
            reporter.add({"kind": "model.request_finished", "request_id": request_id, "data": finish})
            await reporter.close()
        await upstream_resp.aclose()


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def proxy(path: str, request: Request) -> Response:
    if UPSTREAM.endswith("/v1") and path.startswith("v1/"):
        url = f"{UPSTREAM}/{path[3:]}"
    else:
        url = f"{UPSTREAM}/{path}"
    if request.url.query:
        url += f"?{request.url.query}"
    body = await request.body()
    req_json: dict[str, Any] = {}
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            req_json = parsed
    except Exception:
        pass

    if (
        req_json
        and REASONING_VALUE
        and request.method == "POST"
        and (path.endswith("/chat/completions") or path.startswith("v1/chat/completions") or path == "chat/completions")
    ):
        fields: dict[str, Any] = {"reasoning_effort": REASONING_VALUE}
        if REASONING_MODE == "chat_template_kwargs":
            fields["chat_template_kwargs"] = {"reasoning_effort": REASONING_VALUE}
        merge_request_fields(req_json, fields)
        body = json.dumps(req_json).encode("utf-8")

    should_log = path.endswith(LOGGED_PATH_SUFFIXES) and request.method == "POST"
    request_id = uuid.uuid4().hex[:12]
    reporter = Reporter(INGEST_URL) if should_log and INGEST_URL else None
    if reporter is not None:
        reporter.add(
            {
                "kind": "model.request_started",
                "request_id": request_id,
                "data": {
                    "model": req_json.get("model"),
                    "stream": bool(req_json.get("stream")),
                    "path": path,
                },
            }
        )

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length", "connection", "accept-encoding"}
    }
    headers["accept-encoding"] = "identity"
    client: httpx.AsyncClient = request.app.state.client
    upstream_req = client.build_request(request.method, url, headers=headers, content=body)
    try:
        upstream_resp = await client.send(upstream_req, stream=True)
    except httpx.HTTPError as exc:
        if reporter is not None:
            reporter.add(
                {
                    "kind": "model.error",
                    "request_id": request_id,
                    "text": str(exc),
                }
            )
            await reporter.close()
        return Response(
            content=json.dumps({"error": f"model relay upstream error: {exc}"}),
            status_code=502,
            media_type="application/json",
        )

    response_headers = {
        k: v
        for k, v in upstream_resp.headers.items()
        if k.lower() not in {"content-encoding", "content-length", "transfer-encoding", "connection"}
    }
    content_type = upstream_resp.headers.get("content-type", "").lower()

    if upstream_resp.status_code == 200 and "text/event-stream" in content_type:
        return StreamingResponse(
            _consume_sse(upstream_resp, reporter, request_id),
            status_code=upstream_resp.status_code,
            headers=response_headers,
            media_type=upstream_resp.headers.get("content-type"),
        )

    body_bytes = await upstream_resp.aread()
    await upstream_resp.aclose()
    if should_log and reporter is not None:
        try:
            parsed_resp = json.loads(body_bytes)
        except Exception:
            parsed_resp = {}
        if isinstance(parsed_resp, dict):
            choices = parsed_resp.get("choices") or []
            if isinstance(choices, list) and choices and isinstance(choices[0], dict):
                message = choices[0].get("message") or {}
                if isinstance(message, dict):
                    reasoning = (
                        message.get("reasoning_content")
                        or message.get("reasoning")
                        or message.get("thinking")
                    )
                    if isinstance(reasoning, str) and reasoning:
                        reporter.add(
                            {"kind": "model.reasoning", "request_id": request_id, "text": reasoning}
                        )
                    content = message.get("content")
                    if isinstance(content, str) and content:
                        reporter.add(
                            {"kind": "model.content", "request_id": request_id, "text": content}
                        )
        meta = {}
        if isinstance(parsed_resp, dict):
            for key in ("usage", "timings"):
                if isinstance(parsed_resp.get(key), dict):
                    meta[key] = parsed_resp[key]
        reporter.add(
            {
                "kind": "model.request_finished" if upstream_resp.status_code == 200 else "model.error",
                "request_id": request_id,
                "text": "" if upstream_resp.status_code == 200 else body_bytes[:1000].decode(errors="replace"),
                "data": meta,
            }
        )
        await reporter.close()
    return Response(
        content=body_bytes,
        status_code=upstream_resp.status_code,
        headers=response_headers,
        media_type=upstream_resp.headers.get("content-type"),
    )


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("MODEL_PROXY_PORT", "8080")))
