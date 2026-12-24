"""Authentication for the API: who is calling. What a caller may do is decided in `asa_golf.api.authorization`.

Two modes, chosen with ASA_GOLF_AUTH_MODE (see docs/security.md):

- `local` (the default): development on one machine. No credentials are checked; every request is the local developer.
  This is safe only because the `local` environment answers requests made on this machine only
  (`asa_golf.api.network`), and the `staging` environment refuses to start in this mode.
- `oidc`: every request that reads data needs `Authorization: Bearer <access token>`, a JWT issued by the identity
  provider (Clerk). Its signature is checked against the provider's published keys (JWKS). Issuer, audience, expiry,
  issue time and subject are required and checked; the token's lifetime is bounded, so a removed role stops working
  within that time; and, when configured, its authorized party (`azp`) must be an allowed origin. Roles and the
  athlete's player id come only from these verified claims, never from anything else the client sends. With
  ASA_GOLF_OIDC_DEFAULT_ROLE=member, every verified token also carries the standard `member` role (open
  registration). `member,admin` makes every signed-in account an administrator too: only by the project manager's
  explicit decision, and `admin` is never a default without `member`.
"""

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

import jwt
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from .envvars import read_int, read_list, read_text
from .errors import ApiError

AuthMode = Literal["local", "oidc"]
ROLES = ("admin", "coach", "analyst", "athlete", "member")
ROLE_ALIASES = {"player": "athlete"}  # the athlete role's name before Sprint 6
DEFAULT_ROLE_CHOICES = ("member", "admin")  # the roles ASA_GOLF_OIDC_DEFAULT_ROLE may give every signed-in account
# Asymmetric algorithms only: with an HMAC algorithm, anyone holding the provider's public key could sign tokens.
ALGORITHMS = ("RS256", "ES256")
REQUIRED_CLAIMS = ("exp", "iat", "iss", "aud", "sub")
DEFAULT_LEEWAY_SECONDS = 30
DEFAULT_MAX_TOKEN_LIFETIME_SECONDS = 900
MAX_PLAYER_ID = 2**31 - 1


class Viewer(BaseModel):
    id: str
    roles: tuple[str, ...]
    auth_method: AuthMode
    player_id: int | None = None  # an athlete's own player record, from a verified claim


# The developer of a local copy: may read everything and see the API's runtime status.
LOCAL_VIEWER = Viewer(id="local-development", roles=("admin", "analyst"), auth_method="local")


class AuthError(ApiError):
    """Authentication (401), authorization (403) or identity-provider (503) failure, in the API's error format."""

    def __init__(self, status_code: int, code: str, message: str):
        headers = {}
        if status_code == 401:
            headers["WWW-Authenticate"] = 'Bearer error="invalid_token"' if code == "invalid_token" else "Bearer"
        super().__init__(status_code, code, message, headers)


def check_default_roles(roles: tuple[str, ...], name: str) -> None:
    """Default roles are `member`, optionally with `admin`. `admin` alone would leave accounts without the golf data,
    so it is refused, as is any other role."""
    if set(roles) - set(DEFAULT_ROLE_CHOICES) or ("admin" in roles and "member" not in roles):
        raise ValueError(f"{name} must be empty, member, or member,admin")


@dataclass(frozen=True)
class OidcSettings:
    issuer: str
    audience: str
    jwks_url: str
    roles_claim: str = "roles"
    leeway_seconds: int = DEFAULT_LEEWAY_SECONDS
    authorized_parties: tuple[str, ...] = ()  # allowed `azp` values; not checked when empty
    max_token_lifetime_seconds: int = DEFAULT_MAX_TOKEN_LIFETIME_SECONDS
    player_id_claim: str = "player_id"
    default_roles: tuple[str, ...] = ()  # added to every verified token's own roles

    def __post_init__(self) -> None:
        check_default_roles(self.default_roles, "the default roles")


@dataclass(frozen=True)
class AuthSettings:
    mode: AuthMode = "local"
    oidc: OidcSettings | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "AuthSettings":
        """Read the mode and OIDC settings. Any misconfiguration raises, so the API does not start."""
        mode = read_text(env, "ASA_GOLF_AUTH_MODE", "local").lower()
        if mode == "local":
            return cls()
        if mode != "oidc":
            raise ValueError(f"ASA_GOLF_AUTH_MODE must be 'local' or 'oidc', not {mode!r}")
        missing = [name for name in ("ASA_GOLF_OIDC_ISSUER", "ASA_GOLF_OIDC_AUDIENCE", "ASA_GOLF_OIDC_JWKS_URL")
                   if not read_text(env, name)]
        if missing:
            raise ValueError(f"oidc mode needs {', '.join(missing)}")
        if not read_text(env, "ASA_GOLF_OIDC_JWKS_URL").startswith("https://"):
            raise ValueError("ASA_GOLF_OIDC_JWKS_URL must use https")
        parties = read_list(env, "ASA_GOLF_OIDC_AUTHORIZED_PARTIES")
        if any(not party.startswith("https://") and not party.startswith("http://localhost") for party in parties):
            raise ValueError("ASA_GOLF_OIDC_AUTHORIZED_PARTIES must list origins such as https://dashboard.example.edu")
        default_roles = tuple(dict.fromkeys(role.lower() for role in read_list(env, "ASA_GOLF_OIDC_DEFAULT_ROLE")))
        check_default_roles(default_roles, "ASA_GOLF_OIDC_DEFAULT_ROLE")
        return cls("oidc", OidcSettings(
            issuer=read_text(env, "ASA_GOLF_OIDC_ISSUER"), audience=read_text(env, "ASA_GOLF_OIDC_AUDIENCE"),
            jwks_url=read_text(env, "ASA_GOLF_OIDC_JWKS_URL"),
            roles_claim=read_text(env, "ASA_GOLF_OIDC_ROLES_CLAIM") or "roles",
            leeway_seconds=read_int(env, "ASA_GOLF_OIDC_LEEWAY_SECONDS", DEFAULT_LEEWAY_SECONDS, 0, 120),
            authorized_parties=parties,
            max_token_lifetime_seconds=read_int(env, "ASA_GOLF_OIDC_MAX_TOKEN_LIFETIME_SECONDS",
                                                DEFAULT_MAX_TOKEN_LIFETIME_SECONDS, 30, 86_400),
            player_id_claim=read_text(env, "ASA_GOLF_OIDC_PLAYER_ID_CLAIM") or "player_id",
            default_roles=default_roles,
        ))


def roles_from(raw: object) -> tuple[str, ...]:
    """Known roles from a claim that holds one role or a list; aliases are renamed and anything else is ignored."""
    values = [raw] if isinstance(raw, str) else raw if isinstance(raw, list) else []
    roles = {ROLE_ALIASES.get(value, value) for value in values if isinstance(value, str)}
    return tuple(sorted(roles & set(ROLES)))


def player_id_from(raw: object) -> int | None:
    """A positive player id from a claim (a number, or a string of digits); anything else is no player."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, str) and raw.isascii() and raw.isdigit():
        raw = int(raw)
    return raw if isinstance(raw, int) and 1 <= raw <= MAX_PLAYER_ID else None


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
            # keep accepting a withdrawn key until restart. Unknown key ids refresh the set.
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
        lifetime = claims["exp"] - claims["iat"]
        if not 0 < lifetime <= s.max_token_lifetime_seconds:
            raise AuthError(401, "invalid_token", "the access token is invalid or has expired")
        if s.authorized_parties and claims.get("azp") not in s.authorized_parties:
            raise AuthError(401, "invalid_token", "the access token is invalid or has expired")
        roles = tuple(sorted(set(roles_from(claims.get(s.roles_claim))) | set(s.default_roles)))
        return Viewer(id=str(claims["sub"]), roles=roles, auth_method="oidc",
                      player_id=player_id_from(claims.get(s.player_id_claim)))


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

    @property
    def mode(self) -> AuthMode:
        return self.settings.mode

    def authenticate(self, credentials: HTTPAuthorizationCredentials | None) -> Viewer:
        if self.settings.mode == "local":
            return LOCAL_VIEWER
        if credentials is None or not credentials.credentials or self.verifier is None:
            raise AuthError(401, "not_authenticated", "send an access token: Authorization: Bearer <token>")
        return self.verifier.verify(credentials.credentials)


bearer = HTTPBearer(auto_error=False, description="Access token from the identity provider (oidc mode)")
