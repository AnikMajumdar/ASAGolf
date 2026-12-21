"""Database access for the API: one read-only session per request.

The connection string comes from ASA_GOLF_API_DATABASE_URL (intended for a dedicated read-only role) and
falls back to DATABASE_URL for local development. It is read on first use, never logged and never returned
in a response.
"""

import os
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

API_DATABASE_URL_ENV = "ASA_GOLF_API_DATABASE_URL"


class DatabaseNotConfigured(RuntimeError):
    """No database URL is set for the API."""


def database_url() -> str:
    url = os.environ.get(API_DATABASE_URL_ENV) or os.environ.get("DATABASE_URL")
    if not url:
        raise DatabaseNotConfigured(f"set {API_DATABASE_URL_ENV} (or DATABASE_URL for local development)")
    return url


def get_engine(request: Request) -> Engine:
    state = request.app.state
    if state.engine is None:
        state.engine = create_engine(database_url(), pool_pre_ping=True)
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
