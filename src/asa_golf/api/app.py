"""The FastAPI application: read-only analytics for UC Davis women's golf.

Run locally (bound to 127.0.0.1 only):  uv run --env-file .env python -m asa_golf.api
OpenAPI documentation:                  http://127.0.0.1:8000/api/v1/docs
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from .database import DatabaseNotConfigured
from .models import ErrorDetail, ErrorResponse
from .routes import API_VERSION, ApiError, router

DESCRIPTION = """Read-only analytics for UC Davis women's golf.

* Individual data covers UC Davis roster players only. Other schools appear only as teams.
* Hole-level analytics use rounds with hole-by-hole scores only.
* Every statistic carries its sample size (`n`, `n_clusters`), a `status` (`ok`, `insufficient`, `no_data`)
  and `warnings`. Do not show intervals unless the status is `ok`.
"""


def _error(status_code: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message, details=details))
    return JSONResponse(status_code=status_code, content=body.model_dump(exclude_none=True))


def create_app(engine: Engine | None = None) -> FastAPI:
    """Build the app. Without an engine, one is created from the environment on the first request."""
    app = FastAPI(title="ASA Golf Analytics API", version=API_VERSION, description=DESCRIPTION,
                  openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs", redoc_url=None)
    app.state.engine = engine
    app.include_router(router)

    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error(exc.status_code, exc.code, exc.message)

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
