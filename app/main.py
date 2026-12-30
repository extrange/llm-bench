from __future__ import annotations

import mimetypes
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from starlette.middleware.sessions import SessionMiddleware

from . import models
from .api import router as api_router
from .benchmark_seed import seed_benchmark_suite
from .config import Settings, get_settings
from .db import init_db, make_engine, make_sessionmaker

BASE_DIR = Path(__file__).resolve().parent
WEB_DIST = BASE_DIR.parent / "web" / "dist"


def _artifact_headers() -> dict[str, str]:
    return {
        "Content-Security-Policy": (
            "default-src 'self' data: blob:; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; font-src 'self' data:; "
            "media-src 'self' data: blob:; connect-src 'none'; "
            "frame-ancestors *; form-action 'none'; base-uri 'self'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.submissions_dir.mkdir(parents=True, exist_ok=True)
    settings.runs_dir.mkdir(parents=True, exist_ok=True)
    engine = make_engine(settings)
    init_db(engine)
    factory = make_sessionmaker(engine)
    with factory() as session:
        seed_benchmark_suite(session, settings)

    app = FastAPI(title="llm-bench")
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = factory
    app.state.atlas_cache = None
    app.add_middleware(
        SessionMiddleware,
        secret_key="llm-bench-internal-rater-session",
        same_site="lax",
    )
    app.include_router(api_router)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/login")
    def login_redirect():
        return RedirectResponse("/", status_code=303)

    @app.get("/screenshots/{token}/{name}")
    def screenshot_file(token: str, name: str, request: Request):
        if name not in {"desktop.png", "mobile.png"}:
            raise HTTPException(404)
        session = request.app.state.sessionmaker()
        try:
            sub = session.query(models.Submission).filter(models.Submission.tenant_key == token).first()
            if sub is None:
                raise HTTPException(404)
        finally:
            session.close()
        target = request.app.state.settings.data_dir / "screenshots" / token / name
        if not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, media_type="image/png")

    @app.get("/artifacts/{token}/{path:path}")
    def artifact_file(token: str, path: str, request: Request):
        session = request.app.state.sessionmaker()
        try:
            sub = session.query(models.Submission).filter(models.Submission.tenant_key == token).first()
            if sub is None:
                raise HTTPException(404)
        finally:
            session.close()
        root = (request.app.state.settings.submissions_dir / token).resolve()
        target = (root / (path or "index.html")).resolve()
        if not str(target).startswith(str(root) + "/") and target != root:
            raise HTTPException(404)
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            raise HTTPException(404)
        return FileResponse(target, headers=_artifact_headers())

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404)
        if WEB_DIST.is_dir():
            candidate = (WEB_DIST / full_path).resolve()
            if str(candidate).startswith(str(WEB_DIST.resolve())) and candidate.is_file():
                media_type = mimetypes.guess_type(candidate.name)[0]
                headers = {"Cache-Control": "public, max-age=31536000, immutable"} if "/assets/" in str(candidate) else {"Cache-Control": "no-cache"}
                return FileResponse(candidate, media_type=media_type, headers=headers)
            index = WEB_DIST / "index.html"
            if index.is_file():
                return FileResponse(index, media_type="text/html", headers={"Cache-Control": "no-cache"})
        return HTMLResponse(
            "<h1>llm-bench</h1><p>Frontend is not built yet. Run <code>npm run build</code> in <code>web/</code>.</p>",
            status_code=200,
        )

    return app


app = create_app()
