"""The FastAPI application: read-only analytics for UC Davis women's golf.

Run locally (answers this machine only):  uv run --env-file .env python -m asa_golf.api
OpenAPI documentation (local):            http://127.0.0.1:8000/api/v1/docs
Configuration (environments, authentication, limits): asa_golf.api.settings and docs/operations.md.
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

from .authorization import access_control
from .database import DatabaseNotConfigured
from .errors import ApiError
from .models import ErrorDetail, ErrorResponse
from .network import LOCAL_CLIENTS, LOCAL_HOSTS, client_address, host_name
from .observability import configure_logging, log
from .ratelimit import RateLimiter, RateLimitStore
from .routes import API_VERSION, reject_unknown_parameters, router
from .security import Authenticator, AuthSettings
from .settings import ApiSettings

DESCRIPTION = """Read-only analytics for UC Davis women's golf.

* Individual data covers UC Davis roster players only. Other schools appear only as teams.
* Hole-level analytics use rounds with hole-by-hole scores only.
* `/historical` serves the 2021-22 and 2022-23 official results, which have round totals only. They never enter
  hole-level analytics. UC Davis results whose identity is held appear only as an event's `unresolved_entries`.
* Access: in the `local` environment, requests from other machines are refused. With `ASA_GOLF_AUTH_MODE=oidc`, every
  route except `/livez` and `/readyz` needs a bearer access token, and each route needs a permission that the token's
  roles grant (`/me` shows them; the matrix is in docs/security.md). Athlete access is off until approved.
* Rate limits per user and per client address; `429 rate_limited` carries `Retry-After`.
* Every statistic carries its sample size (`n`, `n_clusters`), a `status` (`ok`, `insufficient`, `no_data`)
  and `warnings`. Do not show intervals unless the status is `ok`.
* `meta.data_version` changes only when the data changes (see `/dataset`). Paged lists carry `meta.pagination`.
* Unknown query parameters are refused with `422 unknown_parameter`, so a misspelt filter never returns
  unfiltered data.
* Every response has an `X-Request-ID`; errors repeat it as `error.request_id`.
"""

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",  # responses depend on the caller's permissions; shared caches must not keep them
    "Cross-Origin-Resource-Policy": "same-origin",
}
JSON_CSP = "default-src 'none'; frame-ancestors 'none'"


def _error(request: Request, status_code: int, code: str, message: str, details: list | None = None,
           headers: dict[str, str] | None = None) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details, request_id=request_id))
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True), headers=headers)


def _network_guard(request: Request, settings: ApiSettings) -> JSONResponse | None:
    """See asa_golf.api.network: the local environment answers this machine only; staging answers its hosts only."""
    host = host_name(request.headers.get("host", ""))
    if settings.environment == "local":
        client = request.client.host if request.client else None
        if client not in LOCAL_CLIENTS or host not in LOCAL_HOSTS:
            return _error(request, 403, "local_only", "the API only answers requests made on this machine")
    elif host not in settings.allowed_hosts:
        return _error(request, 400, "invalid_host", "the request's host name is not served here")
    return None


def create_app(engine: Engine | None = None, authenticator: Authenticator | None = None,
               settings: ApiSettings | None = None, rate_limit_store: RateLimitStore | None = None) -> FastAPI:
    """Build the app. Without an engine, one is created from the environment on the first request; without settings
    or an authenticator, they come from the environment. A misconfiguration stops start-up."""
    settings = settings or ApiSettings.from_env()
    authenticator = authenticator or Authenticator.from_settings(AuthSettings.from_env())
    settings.validate(authenticator.mode)
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        # Graceful shutdown: the server has finished in-flight requests; close the pool this app opened.
        if app.state.owns_engine and app.state.engine is not None:
            app.state.engine.dispose()

    docs = settings.docs_enabled
    app = FastAPI(title="ASA Golf Analytics API", version=API_VERSION, description=DESCRIPTION,
                  openapi_url="/api/v1/openapi.json" if docs else None, docs_url="/api/v1/docs" if docs else None,
                  redoc_url=None, lifespan=lifespan,
                  dependencies=[Depends(access_control), Depends(reject_unknown_parameters)])
    app.state.settings = settings
    app.state.engine = engine
    app.state.owns_engine = False
    app.state.authenticator = authenticator
    app.state.rate_limiter = RateLimiter(settings.rate_limits, rate_limit_store)
    app.state.started_at = datetime.now(timezone.utc)
    app.include_router(router)

    @app.middleware("http")
    async def edge(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        started = time.perf_counter()
        request.state.request_id = uuid.uuid4().hex
        peer = request.client.host if request.client else None
        request.state.client_ip = client_address(peer, request.headers.getlist("x-forwarded-for"),
                                                 settings.trusted_proxies)
        blocked = _network_guard(request, settings)
        response: Response
        if blocked is not None:
            response = blocked
        else:
            try:
                response = await call_next(request)
            except Exception:
                log(logging.ERROR, "unhandled_exception", exc_info=True, request_id=request.state.request_id)
                response = _error(request, 500, "internal_error", "an unexpected error occurred")
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if response.headers.get("content-type", "").startswith("application/json"):
            response.headers.setdefault("Content-Security-Policy", JSON_CSP)
        if settings.environment != "local":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        viewer = getattr(request.state, "viewer", None)
        fields: dict[str, Any] = {
            "request_id": request.state.request_id, "method": request.method,
            "route": getattr(route, "path", None), "path": request.url.path, "status": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1), "client": request.state.client_ip,
            "viewer": viewer.id if viewer is not None else None,
        }
        log(logging.WARNING if response.status_code >= 500 else logging.INFO, "request", **fields)
        return response

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error(request, exc.status_code, exc.code, exc.message, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"location": list(e.get("loc", ())), "message": e.get("msg", ""), "type": e.get("type", "")}
                   for e in exc.errors()]
        return _error(request, 422, "invalid_request", "the request has invalid parameters", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(DatabaseNotConfigured)
    async def not_configured(request: Request, exc: DatabaseNotConfigured) -> JSONResponse:
        return _error(request, 503, "database_not_configured", "the API has no database connection configured")

    @app.exception_handler(PoolTimeout)
    async def database_busy(request: Request, exc: PoolTimeout) -> JSONResponse:
        log(logging.WARNING, "database_pool_exhausted", request_id=request.state.request_id)
        return _error(request, 503, "database_busy", "the database is busy; retry shortly", headers={"Retry-After": "2"})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        # Never echo or log database error messages: they can contain connection details.
        log(logging.WARNING, "database_error", request_id=request.state.request_id, error=type(exc).__name__)
        return _error(request, 503, "database_unavailable", "the database could not be reached or queried")

    return app


app = create_app()
