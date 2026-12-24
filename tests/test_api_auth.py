"""Authentication: local development mode and OIDC bearer tokens (with locally generated keys; no network)."""

import time
from types import SimpleNamespace

import jwt
import pytest
from fastapi.testclient import TestClient
from oidc_tokens import (AUDIENCE, EC_KEY, ISSUER, LOCAL, OTHER_KEY, PUBLISHED_KEY, SETTINGS, SIGNING_KEY, published,
                         token)
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from asa_golf.api import create_app
from asa_golf.api.security import JWKS_CACHE_SECONDS, Authenticator, AuthError, AuthSettings, OidcSettings, TokenVerifier
from asa_golf.models import Base


def app_with(signing_key):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return create_app(engine, Authenticator.from_settings(SETTINGS, signing_key=signing_key))


@pytest.fixture(scope="module")
def oidc():
    with TestClient(app_with(lambda _: PUBLISHED_KEY), **LOCAL) as client:
        yield client


def call(client, authorization: str | None = None):
    response = client.get("/api/v1/seasons", headers={"Authorization": authorization} if authorization else {})
    return response.status_code, response.json().get("error", {}).get("code"), response.headers.get("www-authenticate")


def test_a_valid_token_with_a_reading_role_is_accepted(oidc):
    assert call(oidc, f"Bearer {token()}")[0] == 200
    assert call(oidc, f"Bearer {token(roles=['analyst', 'unknown-role'])}")[0] == 200
    assert call(oidc, f"Bearer {token(roles='coach')}")[0] == 200  # a single role may arrive as a string


def test_requests_without_a_bearer_token_are_401(oidc):
    assert call(oidc) == (401, "not_authenticated", "Bearer")
    assert call(oidc, "Basic dXNlcjpwYXNzd29yZA==") == (401, "not_authenticated", "Bearer")


@pytest.mark.parametrize("bad", [
    "not-a-jwt",
    token(exp=int(time.time()) - 3600, iat=int(time.time()) - 7200),  # expired
    token(aud="another-app"),
    token(iss="https://other-issuer.example/"),
    token(sub=None),  # every required claim must be present
    token(key=OTHER_KEY),  # signed by a key the provider does not publish
    token(key=EC_KEY, algorithm="ES256"),  # an allowed algorithm that does not match the published RSA key
    token(key="a-shared-secret-that-is-long-enough-32b", algorithm="HS256"),  # HMAC is refused
    token(key=None, algorithm="none"),  # unsigned
])
def test_invalid_tokens_are_401(oidc, bad):
    assert call(oidc, f"Bearer {bad}") == (401, "invalid_token", 'Bearer error="invalid_token"')


def test_roles_decide_what_may_be_read(oidc):
    assert call(oidc, f"Bearer {token(roles=None)}")[:2] == (403, "forbidden")
    assert call(oidc, f"Bearer {token(roles=['admin'])}")[:2] == (403, "forbidden")
    response = oidc.get("/api/v1/seasons", headers={"Authorization": f"Bearer {token(roles=['player'])}"})
    assert response.status_code == 403 and "athlete access" in response.json()["error"]["message"]


def test_a_key_withdrawn_from_the_published_set_stops_verifying(monkeypatch):
    keys = {"keys": [published(SIGNING_KEY, "key-1")]}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: keys)  # the provider's key set, without a network
    verifier = TokenVerifier(SETTINGS.oidc)  # the production key resolver
    assert verifier.verify(token()).id == "staff-1"

    keys["keys"] = [published(OTHER_KEY, "key-2")]  # the provider withdraws key-1
    later = time.monotonic() + JWKS_CACHE_SECONDS + 1  # just past the key-set cache's lifetime
    monkeypatch.setattr(jwt.jwk_set_cache, "time", SimpleNamespace(monotonic=lambda: later))
    with pytest.raises(AuthError) as refused:
        verifier.verify(token())
    assert refused.value.status_code == 401
    assert verifier.verify(token(key=OTHER_KEY, kid="key-2")).id == "staff-1"


def test_an_unreachable_identity_provider_is_503():
    def unreachable(_token):
        raise jwt.PyJWKClientConnectionError("connection refused")

    with TestClient(app_with(unreachable), **LOCAL) as client:
        assert call(client, f"Bearer {token()}")[:2] == (503, "authentication_unavailable")


def test_the_local_only_guard_still_applies_with_a_valid_token(oidc):
    with TestClient(oidc.app, base_url="http://127.0.0.1:8000", client=("192.0.2.10", 50000)) as remote:
        assert call(remote, f"Bearer {token()}")[:2] == (403, "local_only")


def test_the_openapi_spec_documents_bearer_authentication(oidc):
    spec = oidc.get("/api/v1/openapi.json").json()
    assert spec["components"]["securitySchemes"]["HTTPBearer"]["scheme"] == "bearer"


def test_settings_fail_closed():
    assert AuthSettings.from_env({}).mode == "local"
    full = {"ASA_GOLF_AUTH_MODE": "oidc", "ASA_GOLF_OIDC_ISSUER": ISSUER, "ASA_GOLF_OIDC_AUDIENCE": AUDIENCE,
            "ASA_GOLF_OIDC_JWKS_URL": "https://idp.example.edu/keys"}
    assert AuthSettings.from_env(full).oidc == OidcSettings(ISSUER, AUDIENCE, "https://idp.example.edu/keys")
    for broken in ({"ASA_GOLF_AUTH_MODE": "none"}, {"ASA_GOLF_AUTH_MODE": "oidc"},
                   {**full, "ASA_GOLF_OIDC_JWKS_URL": "http://idp.example.edu/keys"}):
        with pytest.raises(ValueError):
            AuthSettings.from_env(broken)


def test_the_default_roles_are_member_and_optionally_admin():
    full = {"ASA_GOLF_AUTH_MODE": "oidc", "ASA_GOLF_OIDC_ISSUER": ISSUER, "ASA_GOLF_OIDC_AUDIENCE": AUDIENCE,
            "ASA_GOLF_OIDC_JWKS_URL": "https://idp.example.edu/keys"}

    def default_roles(value: str) -> tuple[str, ...]:
        oidc = AuthSettings.from_env({**full, "ASA_GOLF_OIDC_DEFAULT_ROLE": value}).oidc
        assert oidc is not None
        return oidc.default_roles

    assert default_roles("") == () and default_roles(" Member ") == ("member",)
    assert default_roles("member, Admin") == ("member", "admin") and default_roles("admin,member,admin") == ("admin", "member")
    for refused in ("admin", "coach", "member,coach", "athlete", "member,superuser"):
        with pytest.raises(ValueError, match="ASA_GOLF_OIDC_DEFAULT_ROLE"):
            default_roles(refused)
    with pytest.raises(ValueError):
        OidcSettings(ISSUER, AUDIENCE, "https://idp.example.edu/keys", default_roles=("admin",))
    assert OidcSettings(ISSUER, AUDIENCE, "https://idp.example.edu/keys", default_roles=("member", "admin")).default_roles


def test_a_misconfigured_oidc_mode_stops_the_app_from_starting(monkeypatch):
    monkeypatch.setenv("ASA_GOLF_AUTH_MODE", "oidc")
    monkeypatch.delenv("ASA_GOLF_OIDC_ISSUER", raising=False)
    with pytest.raises(ValueError, match="ASA_GOLF_OIDC_ISSUER"):
        create_app()
