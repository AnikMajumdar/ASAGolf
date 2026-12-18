"""Database access for the API: one read-only session per request.

The connection string comes from ASA_GOLF_API_DATABASE_URL (intended for a dedicated read-only role) and
falls back to DATABASE_URL for local development. It is read on first use, never logged and never returned
in a response.
"""

import os
from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine, text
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
    session = Session(engine)
    if engine.dialect.name == "postgresql":
        # Defence in depth: even with a privileged role, this transaction cannot write.
        session.execute(text("SET TRANSACTION READ ONLY"))
    return session


def get_session(request: Request) -> Iterator[Session]:
    session = open_read_only_session(get_engine(request))
    try:
        yield session
    finally:
        session.rollback()
        session.close()
