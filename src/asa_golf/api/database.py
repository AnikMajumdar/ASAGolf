"""Database access for the API: a bounded connection pool and one read-only session per request.

The connection string comes from ASA_GOLF_API_DATABASE_URL (the dedicated read-only role) and, in the local environment
only, falls back to DATABASE_URL. It is read on first use, never logged and never returned in a response.

Pool (asa_golf.api.settings.PoolSettings): at most size + max_overflow connections per instance, which must stay below
the role's connection limit. A request that waits longer than the pool timeout for a connection gets
503 database_busy. Statement time is bounded by the role's statement_timeout (10 s on Neon; docs/security.md).
"""

import os
import threading
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session

from .settings import PoolSettings

API_DATABASE_URL_ENV = "ASA_GOLF_API_DATABASE_URL"


class DatabaseNotConfigured(RuntimeError):
    """No database URL is set for the API."""


def database_url() -> str:
    url = os.environ.get(API_DATABASE_URL_ENV) or os.environ.get("DATABASE_URL")
    if not url:
        raise DatabaseNotConfigured(f"set {API_DATABASE_URL_ENV} (or DATABASE_URL for local development)")
    return url


def create_api_engine(url: str, pool: PoolSettings) -> Engine:
    parsed = make_url(url)
    if parsed.get_backend_name() == "sqlite" and parsed.database in (None, "", ":memory:"):
        return create_engine(parsed)  # one in-memory database per connection; no pool to size
    options: dict = {"pool_pre_ping": True, "pool_size": pool.size, "max_overflow": pool.max_overflow,
                     "pool_timeout": pool.timeout_seconds, "pool_recycle": pool.recycle_seconds}
    if parsed.get_backend_name() == "postgresql":
        options["connect_args"] = {"connect_timeout": pool.connect_timeout_seconds, "application_name": "asa-golf-api"}
    return create_engine(parsed, **options)


_engine_lock = threading.Lock()


def get_engine(request: Request) -> Engine:
    """The app's engine, created on first use. Routes run in a thread pool, so the first requests can arrive together;
    the lock makes sure they share one engine (and one pool) instead of each opening its own."""
    state = request.app.state
    if state.engine is None:
        with _engine_lock:
            if state.engine is None:
                state.engine = create_api_engine(database_url(), state.settings.pool)
                state.owns_engine = True
    return state.engine


def open_read_only_session(engine: Engine) -> Session:
    if engine.dialect.name == "postgresql":
        # Defence in depth: even with a privileged role, this transaction cannot write. psycopg sends
        # BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY with the first statement's round trip, and every
        # statement of the request reads the same snapshot.
        return Session(engine.execution_options(isolation_level="REPEATABLE READ", postgresql_readonly=True))
    return Session(engine)


def get_session(request: Request) -> Iterator[Session]:
    session = open_read_only_session(get_engine(request))
    try:
        yield session
    finally:
        session.rollback()
        session.close()
