import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

ROOT = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL_ENV = "ASA_GOLF_TEST_DATABASE_URL"
# Most tests send many requests from one identity in a burst. Rate limiting has its own tests, which enable it
# explicitly; everywhere else it would only make results depend on test order.
os.environ.setdefault("ASA_GOLF_RATE_LIMIT_ENABLED", "false")


@pytest.fixture(scope="session")
def postgres_url() -> str:
    """A disposable PostgreSQL database for integration tests; the tests are skipped without one.

    The tests drop and recreate its public schema, so the database name must contain "test" and the host
    must not be Neon. Never point this at a shared or production database.
    """
    url = os.environ.get(TEST_DATABASE_URL_ENV)
    if not url:
        pytest.skip(f"{TEST_DATABASE_URL_ENV} is not set")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        pytest.fail(f"{TEST_DATABASE_URL_ENV} must be a PostgreSQL URL")
    if "test" not in (parsed.database or "") or "neon.tech" in (parsed.host or ""):
        pytest.fail(f"{TEST_DATABASE_URL_ENV} must name a disposable test database (name containing 'test'), not Neon")
    return url


@pytest.fixture
def empty_postgres(postgres_url: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """An engine on an empty public schema. DATABASE_URL points at it, so Alembic and the CLIs use it too."""
    engine = create_engine(postgres_url)
    with engine.begin() as connection:
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    monkeypatch.setenv("DATABASE_URL", postgres_url)
    yield engine
    engine.dispose()


@pytest.fixture
def alembic_config() -> Config:
    """The project's migrations, without alembic.ini's logging setup (which would reconfigure pytest's loggers)."""
    config = Config()
    config.set_main_option("script_location", str(ROOT / "alembic"))
    return config
