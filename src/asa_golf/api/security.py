"""Authentication for the API. Every route depends on `current_viewer`.

Two modes, chosen with ASA_GOLF_AUTH_MODE (see docs/api-security.md):

- `local` (the default): development on one machine. No credentials are checked; every request is the local
  developer. This is safe only because the app refuses any request that is not made on this machine
  (`asa_golf.api.app`: LOCAL_CLIENTS and LOCAL_HOSTS), and that guard cannot be switched off.
- `oidc`: every request needs `Authorization: Bearer <access token>`, a JWT issued by the university's OpenID
  Connect identity provider. Its signature is checked against the provider's published keys (JWKS), and its
  issuer, audience, expiry, issue time and subject are required and checked. Roles come from one claim.

Authorization: a viewer needs the `coach` or `analyst` role to read anything. The `player` role is recognised
but refused until the project manager approves how athletes may see their own data.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

AuthMode = Literal["local", "oidc"]
KNOWN_ROLES = frozenset({"coach", "analyst", "player"})
READ_ROLES = frozenset({"coach", "analyst"})
# Asymmetric algorithms only: with an HMAC algorithm, anyone holding the provider's public key could sign tokens.
ALGORITHMS = ("RS256", "ES256")
REQUIRED_CLAIMS = ("exp", "iat", "iss", "aud", "sub")


class Viewer(BaseModel):
    id: str
    roles: tuple[str, ...]
    auth_method: AuthMode


LOCAL_VIEWER = Viewer(id="local-development", roles=("analyst",), auth_method="local")


class AuthError(Exception):
    """Authentication (401), authorization (403) or identity-provider (503) failure, in the API's error format."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code, self.code, self.message = status_code, code, message

    @property
    def headers(self) -> dict[str, str]:
        if self.status_code != 401:
            return {}
        return {"WWW-Authenticate": 'Bearer error="invalid_token"' if self.code == "invalid_token" else "Bearer"}


@dataclass(frozen=True)
class OidcSettings:
    issuer: str
    audience: str
    jwks_url: str
    roles_claim: str = "roles"
    leeway_seconds: int = 30


@dataclass(frozen=True)
class AuthSettings:
    mode: AuthMode = "local"
    oidc: OidcSettings | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "AuthSettings":
        """Read the mode and OIDC settings. Any misconfiguration raises, so the API does not start."""
        mode = env.get("ASA_GOLF_AUTH_MODE", "local").strip().lower()
        if mode == "local":
            return cls()
        if mode != "oidc":
            raise ValueError(f"ASA_GOLF_AUTH_MODE must be 'local' or 'oidc', not {mode!r}")
        missing = [name for name in ("ASA_GOLF_OIDC_ISSUER", "ASA_GOLF_OIDC_AUDIENCE", "ASA_GOLF_OIDC_JWKS_URL")
                   if not env.get(name)]
        if missing:
            raise ValueError(f"oidc mode needs {', '.join(missing)}")
        if not env["ASA_GOLF_OIDC_JWKS_URL"].startswith("https://"):
            raise ValueError("ASA_GOLF_OIDC_JWKS_URL must use https")
        return cls("oidc", OidcSettings(issuer=env["ASA_GOLF_OIDC_ISSUER"], audience=env["ASA_GOLF_OIDC_AUDIENCE"],
                                        jwks_url=env["ASA_GOLF_OIDC_JWKS_URL"],
                                        roles_claim=env.get("ASA_GOLF_OIDC_ROLES_CLAIM") or "roles"))


# token -> the published key that signed it. A PyJWK carries its algorithm, so a token whose "alg" header does not
# match the key's algorithm is refused before its signature is even checked.
SigningKeyResolver = Callable[[str], jwt.PyJWK]
JWKS_CACHE_SECONDS = 300  # a key the provider withdraws stops verifying tokens within this time


class TokenVerifier:
    """Checks a bearer JWT against the identity provider's keys and returns the viewer it names."""

    def __init__(self, settings: OidcSettings, signing_key: SigningKeyResolver | None = None):
        self.settings = settings
        self.jwks: jwt.PyJWKClient | None = None
        if signing_key is None:
            # Only the whole key set is cached, and only for JWKS_CACHE_SECONDS: a per-key cache (cache_keys) would
            # keep accepting a withdrawn key until restart. Unknown key ids refresh the set, with PyJWT's cooldown.
            self.jwks = jwt.PyJWKClient(settings.jwks_url, lifespan=JWKS_CACHE_SECONDS, timeout=5)
            signing_key = self.jwks.get_signing_key_from_jwt
        self._signing_key = signing_key

    def verify(self, token: str) -> Viewer:
        s = self.settings
        try:
            claims = jwt.decode(token, self._signing_key(token), algorithms=list(ALGORITHMS), audience=s.audience,
                                issuer=s.issuer, leeway=s.leeway_seconds, options={"require": list(REQUIRED_CLAIMS)})
        except jwt.PyJWKClientConnectionError as exc:
            raise AuthError(503, "authentication_unavailable", "the identity provider's keys could not be fetched") from exc
        except jwt.PyJWTError as exc:  # every other token, key or key-set problem
            raise AuthError(401, "invalid_token", "the access token is invalid or has expired") from exc
        raw = claims.get(s.roles_claim, [])
        roles = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
        return Viewer(id=str(claims["sub"]), roles=tuple(sorted({r for r in roles if r in KNOWN_ROLES})), auth_method="oidc")


@dataclass(frozen=True)
class Authenticator:
    settings: AuthSettings
    verifier: TokenVerifier | None = None

    @classmethod
    def from_settings(cls, settings: AuthSettings, signing_key: SigningKeyResolver | None = None) -> "Authenticator":
        if settings.mode == "oidc":
            if settings.oidc is None:
                raise ValueError("oidc mode needs OIDC settings")
            return cls(settings, TokenVerifier(settings.oidc, signing_key))
        return cls(settings)

    def authenticate(self, credentials: HTTPAuthorizationCredentials | None) -> Viewer:
        if self.settings.mode == "local":
            return LOCAL_VIEWER
        if credentials is None or not credentials.credentials or self.verifier is None:
            raise AuthError(401, "not_authenticated", "send an access token: Authorization: Bearer <token>")
        return self.verifier.verify(credentials.credentials)


bearer = HTTPBearer(auto_error=False, description="Access token from the university identity provider (oidc mode)")


def current_viewer(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Viewer:
    viewer = request.app.state.authenticator.authenticate(credentials)
    if not READ_ROLES & set(viewer.roles):
        if "player" in viewer.roles:
            raise AuthError(403, "forbidden", "athlete access to the API is not enabled yet")
        raise AuthError(403, "forbidden", "this account has no role that may read the API")
    return viewer
