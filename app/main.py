from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import Settings, get_settings
from app.database import build_engine, build_session_factory
from app.dependencies import ensure_csrf_token
from app.infrastructure.firewall import build_firewall_backend
from app.infrastructure.webfilter import build_webfilter_backend
from app.routers import api, auth, ui
from app.services.bootstrap import create_all_tables, ensure_runtime_directories, initialize_database
from app.services.scheduler import start_scheduler, sync_firewall_state
from app.ui_labels import (
    audit_action_label,
    datetime_label,
    entity_type_label,
    internet_state_label,
    role_label,
    state_source_label,
    whitelist_rule_type_label,
)

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; form-action 'self'; base-uri 'self'; frame-ancestors 'none'",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


def configure_logging(debug: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if debug else logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )


def create_app(settings_override: Settings | None = None) -> FastAPI:
    app_settings = settings_override or get_settings()
    configure_logging(app_settings.debug)
    engine = build_engine(app_settings.database_url)
    session_factory = build_session_factory(engine)
    firewall_backend = build_firewall_backend(app_settings)
    webfilter_backend = build_webfilter_backend(app_settings)
    templates = Jinja2Templates(directory=str(app_settings.template_dir))
    # Render internal enum values as teacher-friendly labels directly in Jinja.
    templates.env.filters["audit_action_label"] = audit_action_label
    templates.env.filters["datetime_label"] = datetime_label
    templates.env.filters["entity_type_label"] = entity_type_label
    templates.env.filters["internet_state_label"] = internet_state_label
    templates.env.filters["role_label"] = role_label
    templates.env.filters["state_source_label"] = state_source_label
    templates.env.filters["whitelist_rule_type_label"] = whitelist_rule_type_label

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Startup centralizes bootstrap, initial policy sync and the scheduler so
        # the same code path is used in development, tests and production.
        ensure_runtime_directories(app_settings)
        create_all_tables(engine)
        with session_factory() as session:
            initialize_database(session, app_settings)
            session.commit()
        sync_firewall_state(session_factory, firewall_backend, app_settings, webfilter_backend)
        scheduler = start_scheduler(session_factory, firewall_backend, app_settings, webfilter_backend)
        app.state.scheduler = scheduler
        yield
        if scheduler:
            scheduler.shutdown(wait=False)
        engine.dispose()

    app = FastAPI(title=app_settings.app_name, debug=app_settings.debug, lifespan=lifespan)
    app.state.settings = app_settings
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.templates = templates
    app.state.firewall_backend = firewall_backend
    app.state.webfilter_backend = webfilter_backend
    # UI routes and API routes both reuse one sync entrypoint after writes.
    app.state.firewall_sync = lambda: sync_firewall_state(
        session_factory,
        firewall_backend,
        app_settings,
        webfilter_backend,
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=app_settings.secret_key,
        session_cookie=app_settings.session_cookie_name,
        https_only=app_settings.session_https_only,
        same_site="lax",
        max_age=60 * 60 * 10,
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        for header_name, header_value in SECURITY_HEADERS.items():
            response.headers.setdefault(header_name, header_value)
        if app_settings.session_https_only or request.url.scheme == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=63072000; includeSubDomains")
        return response

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        if request.url.path.startswith("/api") or request.headers.get("accept") == "application/json":
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
        if exc.status_code == status.HTTP_401_UNAUTHORIZED:
            return RedirectResponse(url="/login", status_code=status.HTTP_303_SEE_OTHER)
        return templates.TemplateResponse(
            request,
            "error.html",
            {
                "page_title": "Fehler",
                "detail": exc.detail,
                "status_code": exc.status_code,
                "current_user": None,
                "csrf_token": ensure_csrf_token(request),
                "flashes": [],
                "internet_state_on": "INTERNET_ON",
                "internet_state_off": "INTERNET_OFF",
            },
            status_code=exc.status_code,
        )

    app.mount("/static", StaticFiles(directory=str(app_settings.static_dir)), name="static")
    app.include_router(auth.router)
    app.include_router(ui.router)
    app.include_router(api.router)

    @app.get("/healthz")
    def healthcheck():
        return {
            "status": "ok",
            "firewall_backend": firewall_backend.mode,
            "webfilter_backend": webfilter_backend.mode,
        }

    return app


app = create_app()
