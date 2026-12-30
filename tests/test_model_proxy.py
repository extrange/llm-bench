import json
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
from fastapi.testclient import TestClient

from app import model_proxy


class _Collector(BaseHTTPRequestHandler):
    events: list[dict] = []

    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("content-length", "0"))
        payload = json.loads(self.rfile.read(length))
        type(self).events.extend(payload.get("events", []))
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok": true}')


def test_model_proxy_streams_and_reports(monkeypatch):
    _Collector.events = []
    server = HTTPServer(("127.0.0.1", 0), _Collector)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    seen_paths = []

    def upstream(request: httpx.Request) -> httpx.Response:
        seen_paths.append(request.url.path)
        chunks = [
            {"choices": [{"index": 0, "delta": {"reasoning_content": "think "}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {"content": "hello"}, "finish_reason": None}]},
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"completion_tokens": 2}},
        ]
        body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())

    monkeypatch.setattr(model_proxy, "UPSTREAM", "http://upstream/v1")
    monkeypatch.setattr(model_proxy, "INGEST_URL", f"http://127.0.0.1:{server.server_address[1]}/ingest")
    model_proxy.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    client = TestClient(model_proxy.app)  # no lifespan: keeps the mocked upstream client
    resp = client.post(
        "/v1/chat/completions",
        json={"model": "local", "messages": [{"role": "user", "content": "hi"}], "stream": True},
    )
    assert resp.status_code == 200
    assert "hello" in resp.text
    assert seen_paths == ["/v1/chat/completions"]
    deadline = time.time() + 3
    while time.time() < deadline and not any(e.get("kind") == "model.request_finished" for e in _Collector.events):
        time.sleep(0.05)
    kinds = [e["kind"] for e in _Collector.events]
    assert "model.request_started" in kinds
    assert "model.reasoning" in kinds
    assert "model.content" in kinds
    assert "model.request_finished" in kinds
    server.shutdown()
    thread.join(timeout=2)


def test_model_proxy_non_streaming(monkeypatch):
    _Collector.events = []
    server = HTTPServer(("127.0.0.1", 0), _Collector)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def upstream(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={
                "choices": [
                    {
                        "message": {"content": "final", "reasoning_content": "because"},
                        "finish_reason": "stop",
                    }
                ]
            },
        )

    monkeypatch.setattr(model_proxy, "UPSTREAM", "http://upstream/v1")
    monkeypatch.setattr(model_proxy, "INGEST_URL", f"http://127.0.0.1:{server.server_address[1]}/ingest")
    model_proxy.app.state.client = httpx.AsyncClient(transport=httpx.MockTransport(upstream))
    client = TestClient(model_proxy.app)
    resp = client.post("/v1/chat/completions", json={"model": "local", "messages": [], "stream": False})
    assert resp.status_code == 200
    assert resp.json()["choices"][0]["message"]["content"] == "final"
    deadline = time.time() + 3
    while time.time() < deadline and not any(e.get("kind") == "model.request_finished" for e in _Collector.events):
        time.sleep(0.05)
    kinds = [e["kind"] for e in _Collector.events]
    assert "model.content" in kinds and "model.reasoning" in kinds
    server.shutdown()
    thread.join(timeout=2)
