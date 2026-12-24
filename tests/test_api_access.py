"""The access-control matrix (docs/security.md) against the running API: every route, as every role; deny by default.

The database is empty: authorization is decided before any data is read, so an allowed request may still answer 404
(no such player), while a refused one always answers 401 or 403.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from oidc_tokens import LOCAL, OIDC, authenticator, bearer, token
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from asa_golf.api import create_app
from asa_golf.api.authorization import ROLE_PERMISSIONS, ROUTE_RULES, AccessRule, Permission, authorize
from asa_golf.api.security import AuthError, OidcSettings, Viewer, player_id_from, roles_from
from asa_golf.api.settings import ApiSettings, RateLimitSettings
from asa_golf.models import Base

DOC = Path(__file__).resolve().parents[1] / "docs/security.md"
OWN, OTHER = 7, 8
SAMPLES = {"{tournament_id}": "234273", "{course_id}": "EB-USA-207", "{event_id}": "2021-09-19-badger-invitational"}
COLUMNS = ("admin", "coach", "analyst", "member", "athlete", "no role")


def documented_matrix() -> dict[str, dict[str, str]]:
    text = DOC.read_text(encoding="utf-8")
    block = text[text.index("<!-- access-matrix:start -->"):text.index("<!-- access-matrix:end -->")].splitlines()
    header = [cell.strip() for cell in next(line for line in block if line.startswith("| Route")).strip("|").split("|")]
    return {cells[0].strip("`"): dict(zip(header[1:], cells[1:]))
            for line in block if line.startswith("| `")
            for cells in [[cell.strip() for cell in line.strip().strip("|").split("|")]]}


MATRIX = documented_matrix()


def empty_engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return engine


def make_app(athlete_access: bool = True, oidc: OidcSettings = OIDC):
    settings = ApiSettings(athlete_access=athlete_access, rate_limits=RateLimitSettings(enabled=False))
    return create_app(empty_engine(), authenticator(oidc), settings)


@pytest.fixture(scope="module")
def client():
    with TestClient(make_app(), **LOCAL) as test_client:
        yield test_client


def url(route: str, player: int = OWN) -> str:
    for placeholder, value in {**SAMPLES, "{player_id}": str(player)}.items():
        route = route.replace(placeholder, value)
    return route


def roles_for(column: str) -> list[str]:
    return [] if column == "no role" else [column]


def test_the_documented_matrix_is_the_implemented_one():
    assert set(MATRIX) == set(ROUTE_RULES)
    for route, row in MATRIX.items():
        rule = ROUTE_RULES[route]
        assert (row["Rule"], row["Rate class"], row["Player filter"]) == (
            rule.policy, rule.rate_class, "players" if rule.player_params else "—"), route


def test_every_route_has_exactly_one_access_rule(client):
    # Included routers are resolved lazily, so the OpenAPI paths are the complete list of routes.
    assert set(client.app.openapi()["paths"]) == set(ROUTE_RULES)


@pytest.mark.parametrize("route", sorted(MATRIX))
@pytest.mark.parametrize("column", COLUMNS)
def test_each_role_gets_what_the_matrix_says(client, route, column):
    def status(player: int) -> int:
        return client.get(url(route, player), headers=bearer(token(roles=roles_for(column), player_id=OWN))).status_code

    expected = MATRIX[route][column]
    if expected == "yes":
        assert status(OWN) not in (401, 403)
    elif expected == "own":
        assert status(OWN) not in (401, 403) and status(OTHER) == 403
    else:
        assert expected == "no" and status(OWN) == 403


@pytest.mark.parametrize("route", sorted(MATRIX))
def test_without_a_valid_token_only_public_routes_answer(client, route):
    public = ROUTE_RULES[route].policy == "public"
    now = 1_700_000_000
    for headers in ({}, bearer("not-a-jwt"), bearer(token(iat=now - 7200, exp=now - 3600))):
        response = client.get(url(route), headers=headers)
        assert (response.status_code == 200) if public else (response.status_code == 401), (route, headers)


def test_athletes_are_refused_while_athlete_access_is_disabled():
    with TestClient(make_app(athlete_access=False), **LOCAL) as client:
        athlete = bearer(token(roles=["athlete"], player_id=OWN))
        response = client.get(f"/api/v1/players/{OWN}/summary", headers=athlete)
        assert response.status_code == 403 and "athlete access" in response.json()["error"]["message"]
        me = client.get("/api/v1/me", headers=athlete).json()
        assert (me["roles"], me["permissions"], me["athlete_access"]) == (["athlete"], [], "disabled")
        legacy_name = client.get(f"/api/v1/players/{OWN}/summary", headers=bearer(token(roles=["player"], player_id=OWN)))
        assert legacy_name.status_code == 403  # "player" is the athlete role's former name


def test_an_athlete_cannot_reach_another_player_by_rewriting_the_id(client):
    athlete = bearer(token(roles=["athlete"], player_id=OWN))
    assert client.get(f"/api/v1/players/{OWN}/summary", headers=athlete).status_code == 404  # allowed; no data
    for disguised in (f"00{OWN}", f"+{OWN}", f"{OWN}.0", f"{OTHER}"):
        assert client.get(f"/api/v1/players/{disguised}/summary", headers=athlete).status_code == 403, disguised
    unlinked = client.get(f"/api/v1/players/{OWN}/summary", headers=bearer(token(roles=["athlete"])))
    assert unlinked.status_code == 403 and "not linked" in unlinked.json()["error"]["message"]


def test_a_player_filter_needs_the_player_permission(monkeypatch):
    monkeypatch.setitem(ROLE_PERMISSIONS, "team-viewer", frozenset({Permission.READ_TEAM}))  # a hypothetical role
    viewer = Viewer(id="u", roles=("team-viewer",), auth_method="oidc")
    rule = AccessRule("team", "expensive", ("player_id",))
    authorize(viewer, rule, {}, ["season"], athlete_access=False)
    with pytest.raises(AuthError) as refused:
        authorize(viewer, rule, {}, ["season", "player_id"], athlete_access=False)
    assert refused.value.status_code == 403


def test_roles_and_player_ids_come_only_from_verified_claims(client):
    assert roles_from(["coach", "Coach", "ADMIN", "superuser", 1, None]) == ("coach",)
    assert roles_from("analyst") == ("analyst",) and roles_from({"roles": "admin"}) == ()
    assert roles_from(["player"]) == ("athlete",) and roles_from(["member"]) == ("member",)
    assert [player_id_from(v) for v in (7, "7", True, 0, -3, "7a", "٣", 2**31, 7.0, None)] == [
        7, 7, None, None, None, None, None, None, None, None]
    coach = bearer(token(roles=["coach"]))
    for attempt in ({"X-Roles": "admin"}, {"X-Role": "admin", "X-Player-Id": str(OWN)}):
        assert client.get("/api/v1/admin/runtime", headers={**coach, **attempt}).status_code == 403
    assert client.get("/api/v1/admin/runtime", params={"role": "admin"}, headers=coach).status_code == 403


def test_a_removed_role_stops_working_within_the_bounded_token_lifetime(client):
    assert client.get("/api/v1/seasons", headers=bearer(token(roles=[]))).status_code == 403
    long_lived = client.get("/api/v1/seasons", headers=bearer(token(lifetime=3600)))
    assert long_lived.status_code == 401 and long_lived.json()["error"]["code"] == "invalid_token"
    assert client.get("/api/v1/seasons", headers=bearer(token(lifetime=OIDC.max_token_lifetime_seconds))).status_code == 200


def test_with_the_default_role_every_signed_in_account_reads_the_data_but_not_admin_routes():
    oidc = OidcSettings(OIDC.issuer, OIDC.audience, OIDC.jwks_url, default_roles=("member",))
    with TestClient(make_app(athlete_access=False, oidc=oidc), **LOCAL) as client:
        new_account = bearer(token(roles=None, sub="user_new"))
        me = client.get("/api/v1/me", headers=new_account).json()
        assert (me["roles"], me["permissions"]) == (["member"], ["read:operations", "read:players", "read:team"])
        for route in sorted(MATRIX):
            if ROUTE_RULES[route].policy != "admin":
                assert client.get(url(route), headers=new_account).status_code not in (401, 403), route
        for attempt in ({"headers": {"X-Roles": "admin"}}, {"params": {"role": "admin"}}):
            headers = {**new_account, **attempt.get("headers", {})}
            refused = client.get("/api/v1/admin/runtime", headers=headers, params=attempt.get("params"))
            assert refused.status_code == 403
        unknown_roles = bearer(token(roles=["superuser", "Admin"]))
        assert client.get("/api/v1/admin/runtime", headers=unknown_roles).status_code == 403

        administrator = bearer(token(roles=["admin"]))
        assert client.get("/api/v1/me", headers=administrator).json()["roles"] == ["admin", "member"]
        assert client.get("/api/v1/admin/runtime", headers=administrator).status_code == 200
        assert client.get("/api/v1/seasons", headers=administrator).status_code == 200
        athlete = bearer(token(roles=["athlete"], player_id=OWN))
        assert client.get(f"/api/v1/players/{OTHER}/summary", headers=athlete).status_code == 404  # allowed; no data
        assert client.get("/api/v1/seasons", headers=bearer(token(lifetime=3600, roles=None))).status_code == 401


def test_the_project_manager_can_make_every_signed_in_account_an_administrator():
    oidc = OidcSettings(OIDC.issuer, OIDC.audience, OIDC.jwks_url, default_roles=("member", "admin"))
    with TestClient(make_app(athlete_access=False, oidc=oidc), **LOCAL) as client:
        new_account = bearer(token(roles=None, sub="user_new"))
        me = client.get("/api/v1/me", headers=new_account).json()
        assert me["roles"] == ["admin", "member"] and "admin" in me["permissions"]
        for route in sorted(MATRIX):
            assert client.get(url(route), headers=new_account).status_code not in (401, 403), route
        assert client.get("/api/v1/seasons", headers=bearer(token(lifetime=3600, roles=None))).status_code == 401


def test_the_authorized_party_is_checked_when_configured():
    oidc = OidcSettings(OIDC.issuer, OIDC.audience, OIDC.jwks_url, authorized_parties=("https://dashboard.example.edu",))
    with TestClient(make_app(oidc=oidc), **LOCAL) as client:
        def code(**claims) -> int:
            return client.get("/api/v1/seasons", headers=bearer(token(**claims))).status_code

        assert code(azp="https://dashboard.example.edu") == 200
        assert code(azp="https://attacker.example") == 401 and code() == 401


def test_routes_without_an_access_rule_are_refused(client):
    client.app.add_api_route("/api/v1/unlisted", lambda: {"secret": True})
    try:
        response = client.get("/api/v1/unlisted", headers=bearer(token(roles=["coach", "admin"])))
        assert response.status_code == 403 and "no access rule" in response.json()["error"]["message"]
    finally:
        client.app.router.routes.pop()


def test_me_reports_the_verified_identity_and_its_permissions(client):
    me = client.get("/api/v1/me", headers=bearer(token(roles=["coach"], player_id=OWN, sub="user_2abc"))).json()
    assert me == {"id": "user_2abc", "auth_method": "oidc", "roles": ["coach"], "athlete_access": "enabled",
                  "permissions": ["read:operations", "read:players", "read:team"], "player_id": OWN}


def test_admin_runtime_reports_the_instance_without_secrets(client):
    client.get("/api/v1/me", headers=bearer(token()))  # any request; the engine is injected, so the pool exists
    runtime = client.get("/api/v1/admin/runtime", headers=bearer(token(roles=["admin"])))
    assert runtime.status_code == 200
    data = runtime.json()
    assert (data["environment"], data["auth_mode"], data["athlete_access"]) == ("local", "oidc", "enabled")
    assert data["rate_limits"]["per_instance"]["read"] == "300/60s:100" and data["database_pool"]["size"] == 5
    assert not any(word in runtime.text.lower() for word in ("password", "postgresql://", "sqlite://", "secret"))


def test_the_local_developer_is_an_analyst_and_administrator():
    with TestClient(create_app(empty_engine(), settings=ApiSettings(rate_limits=RateLimitSettings(enabled=False))),
                    **LOCAL) as client:
        me = client.get("/api/v1/me").json()
        assert (me["id"], me["auth_method"], me["roles"]) == ("local-development", "local", ["admin", "analyst"])
        assert client.get("/api/v1/admin/runtime").status_code == 200 and client.get("/api/v1/seasons").status_code == 200
