from __future__ import annotations

import contextlib
import functools
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .config import Settings

VIEWPORTS = {
    "desktop": {"width": 1440, "height": 900},
    "mobile": {"width": 390, "height": 844},
}


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        return


@contextlib.contextmanager
def _serve(directory: Path):
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def capture_screenshots(settings: Settings, token: str, entry_path: str) -> dict[str, Any]:
    """Capture desktop/mobile screenshots of a static submission.

    Best-effort: if Chromium is not installed (e.g. local unit tests), return
    an error in the manifest without failing the trial.
    """
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # pragma: no cover - optional in local test env
        return {"error": f"playwright unavailable: {exc}", "files": []}
    source = settings.submissions_dir / token
    out_dir = settings.data_dir / "screenshots" / token
    out_dir.mkdir(parents=True, exist_ok=True)
    files: list[str] = []
    errors: list[str] = []
    try:
        with _serve(source) as base, sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            try:
                for name, viewport in VIEWPORTS.items():
                    context = browser.new_context(
                        viewport=viewport,
                        device_scale_factor=1,
                        java_script_enabled=True,
                    )
                    page = context.new_page()

                    def _route(route):
                        url = route.request.url
                        if url.startswith(base) or url.startswith("data:") or url.startswith("blob:"):
                            route.continue_()
                        else:
                            route.abort()

                    page.route("**/*", _route)
                    try:
                        page.goto(f"{base}/{entry_path}", wait_until="networkidle", timeout=15000)
                    except Exception:
                        page.goto(f"{base}/{entry_path}", wait_until="load", timeout=15000)
                    page.wait_for_timeout(500)
                    target = out_dir / f"{name}.png"
                    page.screenshot(path=str(target), full_page=True)
                    files.append(target.name)
                    context.close()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        errors.append(str(exc)[:500])
    return {"files": files, "error": "; ".join(errors)}
