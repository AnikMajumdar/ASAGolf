"""The FastAPI application: read-only analytics for UC Davis women's golf.

Run locally (bound to 127.0.0.1 only):  uv run --env-file .env python -m asa_golf.api
OpenAPI documentation:                  http://127.0.0.1:8000/api/v1/docs
"""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .database import DatabaseNotConfigured
from .models import ErrorDetail, ErrorResponse
from .routes import API_VERSION, ApiError, router
from .security import Authenticator, AuthError, AuthSettings

DESCRIPTION = """Read-only analytics for UC Davis women's golf.

* Individual data covers UC Davis roster players only. Other schools appear only as teams.
* Hole-level analytics use rounds with hole-by-hole scores only.
* `/historical` serves the 2021-22 and 2022-23 official results, which have round totals only. They never enter
  hole-level analytics. UC Davis results whose identity is held appear only as an event's `unresolved_entries`.
* Local only: requests from other machines are refused. With `ASA_GOLF_AUTH_MODE=oidc`, every request also needs
  a bearer access token from the identity provider with the `coach` or `analyst` role.
* Every statistic carries its sample size (`n`, `n_clusters`), a `status` (`ok`, `insufficient`, `no_data`)
  and `warnings`. Do not show intervals unless the status is `ok`.
* `meta.data_version` changes only when the data changes (see `/dataset`). Paged lists carry `meta.pagination`.
* Unknown query parameters are refused with `422 unknown_parameter`, so a misspelt filter never returns
  unfiltered data.
"""

# Until authentication and a read-only database role exist, the API answers this machine only
# (docs/api-security.md). Checking the client address refuses other machines even if the server is started
# on 0.0.0.0, and checking the Host header refuses web pages that reach 127.0.0.1 through DNS rebinding.
LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1"})
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "[::1]"})


def _error(status_code: int, code: str, message: str, details: list | None = None,
           headers: dict[str, str] | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details))
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True), headers=headers)


def _host_name(host_header: str) -> str:
    """The Host header without its port: "127.0.0.1:8000" -> "127.0.0.1", "[::1]:8000" -> "[::1]"."""
    if host_header.startswith("["):
        return host_header[: host_header.find("]") + 1]
    return host_header.split(":", 1)[0]


def create_app(engine: Engine | None = None, authenticator: Authenticator | None = None) -> FastAPI:
    """Build the app. Without an engine, one is created from the environment on the first request. Without an
    authenticator, the mode comes from the environment (ASA_GOLF_AUTH_MODE); a misconfiguration stops start-up."""
    app = FastAPI(title="ASA Golf Analytics API", version=API_VERSION, description=DESCRIPTION,
                  openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs", redoc_url=None)
    app.state.engine = engine
    app.state.authenticator = authenticator or Authenticator.from_settings(AuthSettings.from_env())
    app.include_router(router)

    @app.middleware("http")
    async def local_only(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        client = request.client.host if request.client else None
        if client not in LOCAL_CLIENTS or _host_name(request.headers.get("host", "")) not in LOCAL_HOSTS:
            return _error(403, "local_only", "the API only answers requests made on this machine")
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message)

    @app.exception_handler(AuthError)
    async def auth_error(request: Request, exc: AuthError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"location": list(e.get("loc", ())), "message": e.get("msg", ""), "type": e.get("type", "")}
                   for e in exc.errors()]
        return _error(422, "invalid_request", "the request has invalid parameters", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _error(exc.status_code, code, str(exc.detail))

    @app.exception_handler(DatabaseNotConfigured)
    async def not_configured(request: Request, exc: DatabaseNotConfigured) -> JSONResponse:
        return _error(503, "database_not_configured", "the API has no database connection configured")

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError) -> JSONResponse:
        # Never echo database errors: they can contain connection details.
        return _error(503, "database_unavailable", "the database could not be reached or queried")

    return app


app = create_app()
