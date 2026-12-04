"""FastAPI application factory.

* mode ``console``: bound to 127.0.0.1:8080, serves the TV interface (``ui/``).
* mode ``admin``  : bound to the LAN over HTTPS (:8443), serves the dashboard (``admin/``).
"""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..backup.manager import BackupError
from ..gaming.launch import LaunchError
from ..gaming.library import LibraryError
from ..gaming.moonlight import MoonlightError
from ..helper.client import HelperError
from ..network.nm import NetworkError
from ..store.catalog import CatalogError
from ..system.disks import DiskError
from ..system.services import ServiceError
from .routes import admin, auth, games, network, store, system
from .state import AppState

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def create_app(st: AppState) -> FastAPI:
    app = FastAPI(title="NEXORA OS API", version=__version__, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json")
    app.state.nx = st

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        if st.mode == "admin":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    domain_errors = (HelperError, BackupError, LaunchError, LibraryError, MoonlightError, NetworkError,
                     CatalogError, DiskError, ServiceError)

    async def domain_error(request: Request, exc: Exception):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    for cls in domain_errors:
        app.add_exception_handler(cls, domain_error)

    @app.exception_handler(Exception)
    async def errors(request: Request, exc: Exception):
        st.db.log_event("api", f"erreur interne sur {request.url.path}: {exc.__class__.__name__}", "error")
        return JSONResponse({"detail": "erreur interne du serveur"}, status_code=500)

    for r in (auth.router, system.router, network.router, store.router, games.router, admin.router):
        app.include_router(r)

    front = st.ctx.paths.ui_dir if st.mode == "console" else st.ctx.paths.admin_dir
    if front.is_dir():
        app.mount("/static", StaticFiles(directory=front), name="static")

        @app.get("/", include_in_schema=False)
        def index():
            return FileResponse(front / "index.html", headers={"Cache-Control": "no-cache"})

        @app.get("/favicon.ico", include_in_schema=False)
        def favicon():
            return RedirectResponse("/static/assets/logo.svg" if (front / "assets/logo.svg").exists() else "/")

    return app
