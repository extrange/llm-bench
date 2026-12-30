import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from app.runners.base import chat_completion


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def do_POST(self):
        length = int(self.headers.get("content-length", "0"))
        body = json.loads(self.rfile.read(length))
        assert body["stream"] is True
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        chunks = [
            {"choices": [{"delta": {"reasoning_content": "step one"}}]},
            {"choices": [{"delta": {"content": "final "}}]},
            {"choices": [{"delta": {"content": "answer"}, "finish_reason": "stop"}], "usage": {"completion_tokens": 3}},
        ]
        for chunk in chunks:
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


def test_chat_completion_streams_events():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    events = []
    record, _ = chat_completion(
        f"http://127.0.0.1:{server.server_address[1]}/v1",
        [{"role": "user", "content": "hi"}],
        on_event=lambda kind, text, meta: events.append((kind, text, meta)),
        request_id="req-test",
    )
    server.shutdown()
    thread.join(timeout=2)
    assert record["content"] == "final answer"
    assert record["reasoning_content"] == "step one"
    assert record["usage"] == {"completion_tokens": 3}
    kinds = [e[0] for e in events]
    assert kinds[0] == "model.request_started" and kinds[-1] == "model.request_finished"
    assert ("model.reasoning", "step one", {"request_id": "req-test"}) in events
    assert any(k == "model.content" and t == "final " for k, t, _ in events)
