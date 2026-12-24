"""The read-only database role SQL exactly as docs/security.md presents it for approval."""

import re
from pathlib import Path

DOC = Path(__file__).resolve().parents[1] / "docs/security.md"
ROLE = "asa_golf_api_readonly"
PASSWORD_PLACEHOLDER = "'<generated; kept in a secret manager>'"
DOCUMENTED_DATABASE = "neondb"


def sql_block_after(marker: str) -> str:
    """The first SQL block after `marker` in the security document."""
    text = DOC.read_text(encoding="utf-8")
    start = text.index(marker)
    match = re.search(r"```sql\n(.*?)```", text[start:], re.S)
    if match is None:
        raise ValueError(f"no SQL block after {marker!r}")
    return match.group(1)


def documented_sql() -> str:
    """The read-only role's SQL: the first SQL block after "Run as the database owner"."""
    return sql_block_after("Run as the database owner")


def data_api_revocation(owner: str) -> list[str]:
    """The documented removal of the Neon Data API's grants, for a database owned by `owner` instead of neondb_owner."""
    sql = sql_block_after("<!-- data-api-revocation -->").replace("FOR ROLE neondb_owner", f'FOR ROLE "{owner}"')
    return [s.strip() for s in sql.split(";") if s.strip()]


def granted_tables() -> set[str]:
    grant = re.search(rf"GRANT SELECT ON (.*?) TO {ROLE};", documented_sql(), re.S)
    if grant is None:
        raise ValueError("no GRANT SELECT statement")
    return {name.strip() for name in grant.group(1).split(",")}


def statements(database: str, password: str, role: str = ROLE) -> list[str]:
    """The documented statements for another database, a test password and (for tests that must not touch a role other
    databases on the same server use) another role name; nothing else is changed."""
    sql = documented_sql().replace(ROLE, role)
    if sql.count(PASSWORD_PLACEHOLDER) != 1 or f" {DOCUMENTED_DATABASE} " not in sql:
        raise ValueError("the documented SQL no longer has the expected placeholders")
    sql = sql.replace(PASSWORD_PLACEHOLDER, "'" + password.replace("'", "''") + "'")
    sql = sql.replace(f"DATABASE {DOCUMENTED_DATABASE} ", f'DATABASE "{database}" ')
    return [s.strip() for s in sql.split(";") if s.strip()]
