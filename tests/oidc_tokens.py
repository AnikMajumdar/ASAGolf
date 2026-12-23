"""A test identity provider: locally generated signing keys and tokens shaped like the Clerk JWT template tokens the API
expects (docs/security.md). No network is used, and nothing here is a real credential."""

import json
import time
from collections.abc import Callable

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import RSAAlgorithm

from asa_golf.api.security import Authenticator, AuthSettings, OidcSettings

ISSUER = "https://idp.example.edu/"
AUDIENCE = "asa-golf-api"
LOCAL = {"base_url": "http://127.0.0.1:8000", "client": ("127.0.0.1", 50000)}
SIGNING_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EC_KEY = ec.generate_private_key(ec.SECP256R1())
OIDC = OidcSettings(issuer=ISSUER, audience=AUDIENCE, jwks_url="https://idp.example.edu/keys")
SETTINGS = AuthSettings("oidc", OIDC)


def published(private_key, kid: str) -> dict:
    """The public half of an RSA key as the identity provider publishes it (a JWK)."""
    return {**json.loads(RSAAlgorithm.to_jwk(private_key.public_key())), "kid": kid, "alg": "RS256", "use": "sig"}


PUBLISHED_KEY = jwt.PyJWK.from_dict(published(SIGNING_KEY, "key-1"))


def token(key=SIGNING_KEY, algorithm="RS256", kid="key-1", lifetime: int = 300, **claims) -> str:
    """A signed access token; pass a claim as None to leave it out."""
    now = int(time.time())
    payload = {"sub": "staff-1", "iss": ISSUER, "aud": AUDIENCE, "iat": now, "exp": now + lifetime, "roles": ["coach"],
               **claims}
    return jwt.encode({k: v for k, v in payload.items() if v is not None}, key, algorithm=algorithm, headers={"kid": kid})


def authenticator(oidc: OidcSettings = OIDC,
                  signing_key: Callable[[str], jwt.PyJWK] = lambda _: PUBLISHED_KEY) -> Authenticator:
    return Authenticator.from_settings(AuthSettings("oidc", oidc), signing_key=signing_key)


def bearer(value: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {value}"}
