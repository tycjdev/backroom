import logging
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backroom import __version__, errors
from backroom.api import agent, auth_routes, automation, cmdb, desk, itil, kb, keys_audit, people, reports, system
from backroom.config import get_settings
from backroom.context import request_id_var
from backroom.logging_setup import configure

log = logging.getLogger("backroom.http")

API_PREFIX = "/api/v1"


def create_app() -> FastAPI:
    settings = get_settings()
    configure(settings.log_level, settings.log_json)
    if settings.sentry_dsn:
        try:
            import sentry_sdk

            sentry_sdk.init(dsn=settings.sentry_dsn, release=f"backroom@{__version__}", traces_sample_rate=0.0)
        except ImportError:
            log.warning("BACKROOM_SENTRY_DSN is set but sentry-sdk is not installed")

    app = FastAPI(
        title="Backroom API",
        version=__version__,
        description="Self-hosted IT service management. Every screen in Backroom uses this API.",
        docs_url="/docs",
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json",
    )
    errors.install(app)

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex[:16]
        rid = rid[:40]
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        ms = round((time.perf_counter() - start) * 1000, 1)
        response.headers["x-request-id"] = rid
        response.headers["x-content-type-options"] = "nosniff"
        response.headers["referrer-policy"] = "same-origin"
        response.headers["x-frame-options"] = "DENY"
        if request.url.path.startswith(API_PREFIX):
            response.headers["cache-control"] = "no-store"
            log.info(
                "request",
                extra={
                    "request_id": rid,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": ms,
                    "user_id": getattr(request.state, "user_id", None),
                },
            )
        return response

    for module in (system, auth_routes, people, keys_audit, cmdb, reports, desk, kb, itil, agent, automation):
        app.include_router(module.router, prefix=API_PREFIX)

    @app.get("/health", include_in_schema=False)
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    static_dir = settings.static_dir
    if static_dir and Path(static_dir, "index.html").exists():
        root = Path(static_dir)
        app.mount("/assets", StaticFiles(directory=root / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            file = (root / path).resolve()
            if path and file.is_file() and root.resolve() in file.parents:
                return FileResponse(file)
            return FileResponse(root / "index.html", headers={"cache-control": "no-cache"})

    return app


app = create_app()
