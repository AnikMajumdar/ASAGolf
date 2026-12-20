from role_sql import granted_tables, statements

from asa_golf.models import Base


def test_the_read_only_role_is_granted_exactly_the_application_tables():
    # Every table the API reads, and nothing else: alembic_version is not an application table.
    assert granted_tables() == set(Base.metadata.tables)


def test_the_documented_role_sql_only_creates_the_role_and_grants_reads():
    sql = statements("test_db", "test-password")
    assert [s.split()[0] for s in sql] == ["CREATE", "ALTER", "ALTER", "ALTER", "GRANT", "GRANT", "GRANT"]
    assert all(s.startswith(("CREATE ROLE asa_golf_api_readonly", "ALTER ROLE asa_golf_api_readonly", "GRANT CONNECT",
                             "GRANT USAGE", "GRANT SELECT")) for s in sql)
