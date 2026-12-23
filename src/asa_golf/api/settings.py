"""The API's runtime configuration, read once at start-up. An invalid or unsafe combination raises, so a misconfigured
API never starts (fail closed). Every variable is listed in docs/operations.md.

Environments (ASA_GOLF_ENVIRONMENT):
- `local` (the default): one developer's machine. Requests from other machines are refused.
- `staging`: the restricted, deployed API (on Vercel, both its preview and production deployments). It refuses to
  start unless authentication is `oidc`, the allowed host names are known, the API has its own (read-only) database
  URL, the database owner's DATABASE_URL is absent from its environment, and rate limiting is on. A public
  `production` environment is not approved and does not exist.
"""

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal

from .envvars import read_flag, read_float, read_int, read_list, read_text
from .network import LOCAL_HOSTS, IPNetwork, parse_networks

Environment = Literal["local", "staging"]
RateClass = Literal["unauthenticated", "auth_failure", "read", "expensive", "admin"]
RATE_CLASSES: tuple[RateClass, ...] = ("unauthenticated", "auth_failure", "read", "expensive", "admin")
RATE_PATTERN = re.compile(r"^(\d{1,6})/(\d{1,5})s(?::(\d{1,6}))?$")
# Host names Vercel gives a deployment, as system environment variables: the deployment's own URL, its git branch
# alias and the project's production domain. Each holds a host name without a scheme.
VERCEL_HOST_VARIABLES = ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL")


@dataclass(frozen=True)
class Rate:
    """`requests` per `period_seconds` on average, and at most `burst` at once (a token bucket)."""

    requests: int
    period_seconds: int
    burst: int

    @property
    def per_second(self) -> float:
        return self.requests / self.period_seconds

    def per_instance(self, instances: int) -> "Rate":
        """This instance's share when a load balancer spreads requests over `instances` instances."""
        return Rate(max(1, math.ceil(self.requests / instances)), self.period_seconds,
                    max(1, math.ceil(self.burst / instances)))

    def __str__(self) -> str:
        return f"{self.requests}/{self.period_seconds}s:{self.burst}"


DEFAULT_RATES: Mapping[RateClass, Rate] = MappingProxyType({
    "unauthenticated": Rate(60, 60, 20),  # per client address: health probes, requests without a token
    "auth_failure": Rate(10, 60, 5),  # per client address: rejected tokens
    "read": Rate(300, 60, 100),  # per user: catalog and single-record routes
    "expensive": Rate(120, 60, 40),  # per user: routes that compute over every round or event
    "admin": Rate(30, 60, 10),  # per user: administrative routes
})


def parse_rate(name: str, value: str) -> Rate:
    """"120/60s:40" is 120 requests per 60 seconds with bursts of up to 40; without ":40" the burst is a third."""
    match = RATE_PATTERN.match(value)
    if match is None:
        raise ValueError(f"{name} must look like 120/60s or 120/60s:40")
    requests, period = int(match[1]), int(match[2])
    burst = int(match[3]) if match[3] else max(1, requests // 3)
    if requests < 1 or period < 1 or burst < 1:
        raise ValueError(f"{name} must be positive")
    return Rate(requests, period, burst)


@dataclass(frozen=True)
class RateLimitSettings:
    enabled: bool = True
    instances: int = 1  # instances behind the load balancer; each enforces its share of every limit
    rates: Mapping[RateClass, Rate] = field(default_factory=lambda: dict(DEFAULT_RATES))

    def rate(self, rate_class: RateClass) -> Rate:
        return self.rates[rate_class].per_instance(self.instances)

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "RateLimitSettings":
        rates = {}
        for rate_class in RATE_CLASSES:
            name = f"ASA_GOLF_RATE_LIMIT_{rate_class.upper()}"
            value = read_text(env, name)
            rates[rate_class] = parse_rate(name, value) if value else DEFAULT_RATES[rate_class]
        return cls(enabled=read_flag(env, "ASA_GOLF_RATE_LIMIT_ENABLED", True),
                   instances=read_int(env, "ASA_GOLF_RATE_LIMIT_INSTANCES", 1, 1, 20), rates=rates)


@dataclass(frozen=True)
class PoolSettings:
    """SQLAlchemy connection pool of one API instance. size + max_overflow must stay below the database role's
    connection limit (10 for the read-only role on Neon), divided by the number of instances."""

    size: int = 5
    max_overflow: int = 5
    timeout_seconds: float = 10.0  # waiting for a free connection; then 503 database_busy
    recycle_seconds: int = 300
    connect_timeout_seconds: int = 10

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "PoolSettings":
        return cls(size=read_int(env, "ASA_GOLF_DB_POOL_SIZE", 5, 1, 50),
                   max_overflow=read_int(env, "ASA_GOLF_DB_MAX_OVERFLOW", 5, 0, 50),
                   timeout_seconds=read_float(env, "ASA_GOLF_DB_POOL_TIMEOUT_SECONDS", 10.0, 0.1, 60.0),
                   recycle_seconds=read_int(env, "ASA_GOLF_DB_POOL_RECYCLE_SECONDS", 300, 30, 86_400),
                   connect_timeout_seconds=read_int(env, "ASA_GOLF_DB_CONNECT_TIMEOUT_SECONDS", 10, 1, 60))


@dataclass(frozen=True)
class ApiSettings:
    environment: Environment = "local"
    allowed_hosts: frozenset[str] = LOCAL_HOSTS
    trusted_proxies: tuple[IPNetwork, ...] = ()
    docs_enabled: bool = True
    athlete_access: bool = False  # PM decision pending: athletes are refused until it is approved
    rate_limits: RateLimitSettings = field(default_factory=RateLimitSettings)
    pool: PoolSettings = field(default_factory=PoolSettings)
    log_level: str = "INFO"

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "ApiSettings":
        environment = read_text(env, "ASA_GOLF_ENVIRONMENT", "local").lower()
        if environment not in ("local", "staging"):
            raise ValueError("ASA_GOLF_ENVIRONMENT must be 'local' or 'staging'")
        staging = environment == "staging"
        hosts = frozenset(host.lower() for host in read_list(env, "ASA_GOLF_ALLOWED_HOSTS"))
        proxies = parse_networks(read_list(env, "ASA_GOLF_TRUSTED_PROXIES"), "ASA_GOLF_TRUSTED_PROXIES")
        vercel_hosts = read_flag(env, "ASA_GOLF_ALLOW_VERCEL_HOSTS", False)
        if not staging and (hosts or proxies or vercel_hosts):
            raise ValueError("ASA_GOLF_ALLOWED_HOSTS, ASA_GOLF_ALLOW_VERCEL_HOSTS and ASA_GOLF_TRUSTED_PROXIES apply to "
                             "the staging environment only")
        if vercel_hosts:
            hosts |= {name for name in (read_text(env, var).lower() for var in VERCEL_HOST_VARIABLES) if name}
        if staging:
            if not read_text(env, "ASA_GOLF_API_DATABASE_URL"):
                raise ValueError("staging needs ASA_GOLF_API_DATABASE_URL (the read-only role)")
            if read_text(env, "DATABASE_URL"):
                raise ValueError("staging must not have DATABASE_URL (the database owner) in the API's environment")
        log_level = read_text(env, "ASA_GOLF_LOG_LEVEL", "INFO").upper()
        if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR"):
            raise ValueError("ASA_GOLF_LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR")
        settings = cls(environment="staging" if staging else "local",
                       allowed_hosts=hosts if staging else LOCAL_HOSTS, trusted_proxies=proxies,
                       docs_enabled=read_flag(env, "ASA_GOLF_API_DOCS", not staging),
                       athlete_access=read_flag(env, "ASA_GOLF_ATHLETE_ACCESS", False),
                       rate_limits=RateLimitSettings.from_env(env), pool=PoolSettings.from_env(env), log_level=log_level)
        return settings

    def validate(self, auth_mode: str) -> None:
        """Checks that need the authentication mode too. Called when the app is built."""
        if self.environment != "staging":
            return
        if auth_mode != "oidc":
            raise ValueError("staging needs ASA_GOLF_AUTH_MODE=oidc")
        if not self.allowed_hosts or any("*" in host or not host for host in self.allowed_hosts):
            raise ValueError("staging needs ASA_GOLF_ALLOWED_HOSTS (or ASA_GOLF_ALLOW_VERCEL_HOSTS on Vercel): the exact "
                             "host names, without wildcards")
        if not self.rate_limits.enabled:
            raise ValueError("staging needs rate limiting (ASA_GOLF_RATE_LIMIT_ENABLED)")
