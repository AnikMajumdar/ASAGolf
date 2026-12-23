"""Operational behaviour of the API: rate limits, probes, response headers, request ids, logs, the connection pool,
fail-closed configuration and the staging network rules. Rate limits use a fake clock, so no test sleeps."""

import json
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from oidc_tokens import LOCAL, authenticator, bearer, token
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from asa_golf.api import create_app
from asa_golf.api.database import create_api_engine, get_engine
from asa_golf.api.network import client_address, parse_networks
from asa_golf.api.observability import LOGGER_NAME, JsonFormatter
from asa_golf.api.ratelimit import MemoryRateLimitStore
from asa_golf.api.security import Authenticator, AuthSettings
from asa_golf.api.settings import DEFAULT_RATES, ApiSettings, PoolSettings, Rate, RateLimitSettings, parse_rate
from asa_golf.models import Base, Season

HOST = "api.asa-golf.test"
STAGING_ENV = {"ASA_GOLF_ENVIRONMENT": "staging", "ASA_GOLF_API_DATABASE_URL": "postgresql+psycopg://ro@db.example/x",
               "ASA_GOLF_ALLOWED_HOSTS": HOST}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def memory_engine():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return engine


def limits(**rates: str) -> RateLimitSettings:
    return RateLimitSettings(rates={**DEFAULT_RATES, **{name: parse_rate(name, value) for name, value in rates.items()}})


def staging(**overrides) -> ApiSettings:
    return ApiSettings(**{"environment": "staging", "allowed_hosts": frozenset({HOST}), "docs_enabled": False,
                          **overrides})


# --- Rate limiting --------------------------------------------------------------------------------------------

def test_a_bucket_allows_a_burst_then_refills_at_the_average_rate():
    clock = Clock()
    store, rate = MemoryRateLimitStore(clock), Rate(60, 60, 3)  # one per second on average, bursts of three
    assert [store.take("k", rate, True).allowed for _ in range(4)] == [True, True, True, False]
    refused = store.take("k", rate, True)
    assert not refused.allowed and refused.retry_after == pytest.approx(1.0)
    clock.now += 1
    assert store.take("k", rate, True).allowed and not store.take("k", rate, True).allowed
    clock.now += 600  # a long pause refills only up to the burst
    assert [store.take("k", rate, True).allowed for _ in range(4)] == [True, True, True, False]
    assert store.take("other", rate, True).allowed  # buckets are per key


def test_rates_are_parsed_strictly_and_shared_between_instances():
    assert parse_rate("X", "120/60s:40") == Rate(120, 60, 40) and parse_rate("X", "120/60s") == Rate(120, 60, 40)
    for bad in ("120 per minute", "0/60s", "120/0s", "-1/60s", "120/60s:0"):
        with pytest.raises(ValueError, match="X"):
            parse_rate("X", bad)
    assert Rate(300, 60, 100).per_instance(3) == Rate(100, 60, 34)
    assert RateLimitSettings(instances=2).rate("admin") == Rate(15, 60, 5)


def test_a_limit_answers_429_with_retry_after_and_recovers_after_the_window():
    clock = Clock()
    app = create_app(memory_engine(), settings=ApiSettings(rate_limits=limits(read="3/60s:3")),
                     rate_limit_store=MemoryRateLimitStore(clock))
    with TestClient(app, **LOCAL) as client:
        remaining = [client.get("/api/v1/seasons").headers["x-ratelimit-remaining"] for _ in range(3)]
        assert remaining == ["2", "1", "0"]
        refused = client.get("/api/v1/seasons")
        assert refused.status_code == 429 and refused.headers["retry-after"] == "20"  # 3 per minute: one per 20 s
        assert refused.json()["error"] == {"code": "rate_limited", "message": "too many requests; retry after 20 s",
                                           "request_id": refused.headers["x-request-id"]}
        clock.now += 19
        assert client.get("/api/v1/seasons").status_code == 429
        clock.now += 1
        assert client.get("/api/v1/seasons").status_code == 200


def test_changing_parameters_or_routes_does_not_bypass_a_limit():
    app = create_app(memory_engine(), settings=ApiSettings(rate_limits=limits(read="3/60s:3")),
                     rate_limit_store=MemoryRateLimitStore(Clock()))
    with TestClient(app, **LOCAL) as client:
        paths = ["/seasons", "/tournaments?season=2024-25", "/tournaments?order=desc&limit=5", "/seasons?x=1",
                 "/historical/events?offset=1", "/team/results?season=2021-22"]
        assert [client.get(f"/api/v1{p}").status_code for p in paths] == [200, 200, 200, 429, 429, 429]
        assert client.get("/api/v1/team/timeline").status_code == 200  # another class has its own bucket


def test_each_user_has_their_own_limits():
    app = create_app(memory_engine(), authenticator(), ApiSettings(rate_limits=limits(expensive="1/60s:1")),
                     MemoryRateLimitStore(Clock()))
    with TestClient(app, **LOCAL) as client:
        first, second = bearer(token(sub="user_a")), bearer(token(sub="user_b"))
        assert client.get("/api/v1/team/timeline", headers=first).status_code == 200
        assert client.get("/api/v1/team/timeline", headers=first).status_code == 429
        assert client.get("/api/v1/team/timeline", headers=second).status_code == 200


def test_requests_without_a_token_and_rejected_tokens_are_limited_per_address():
    app = create_app(memory_engine(), authenticator(),
                     ApiSettings(rate_limits=limits(unauthenticated="2/60s:2", auth_failure="2/60s:2")),
                     MemoryRateLimitStore(Clock()))
    other_address = {"base_url": "http://127.0.0.1:8000", "client": ("::1", 50000)}
    with TestClient(app, **LOCAL) as client, TestClient(app, **other_address) as neighbour:
        assert [client.get("/api/v1/seasons").status_code for _ in range(3)] == [401, 401, 429]
        assert client.get("/api/v1/livez").status_code == 429  # probes share the address's unauthenticated budget
        bad = bearer("not-a-jwt")
        assert [client.get("/api/v1/seasons", headers=bad).status_code for _ in range(3)] == [401, 401, 429]
        # Once an address has used up its failures, even a valid token waits: guessing is slowed down.
        assert client.get("/api/v1/seasons", headers=bearer(token())).status_code == 429
        assert neighbour.get("/api/v1/seasons", headers=bearer(token())).status_code == 200


def test_forwarded_for_is_read_only_from_trusted_proxies_and_from_the_right():
    proxies = parse_networks(["10.0.0.0/8", "2001:db8::/32"], "TEST")
    assert client_address("10.1.2.3", ["203.0.113.9"], proxies) == "203.0.113.9"
    assert client_address("10.1.2.3", ["1.1.1.1, 203.0.113.9"], proxies) == "203.0.113.9"  # the left part is the client's
    assert client_address("10.1.2.3", ["203.0.113.9, 10.9.9.9"], proxies) == "203.0.113.9"  # through two proxies
    assert client_address("10.1.2.3", ["203.0.113.9", "10.9.9.9"], proxies) == "203.0.113.9"  # repeated headers
    assert client_address("198.51.100.7", ["1.2.3.4"], proxies) == "198.51.100.7"  # not a proxy: header ignored
    assert client_address("10.1.2.3", ["not-an-address"], proxies) == "10.1.2.3"
    assert client_address("10.1.2.3", [], proxies) == "10.1.2.3" and client_address(None, [], proxies) == "unknown"
    assert client_address("10.1.2.3", ["1.2.3.4"], ()) == "10.1.2.3"
    with pytest.raises(ValueError, match="TEST"):
        parse_networks(["10.0.0.0/8", "proxy.example"], "TEST")


def test_staging_limits_each_client_by_its_real_address():
    settings = staging(trusted_proxies=parse_networks(["10.0.0.0/8"], "T"), rate_limits=limits(unauthenticated="1/60s:1"))
    app = create_app(memory_engine(), authenticator(), settings, MemoryRateLimitStore(Clock()))
    via_proxy = {"base_url": f"https://{HOST}", "client": ("10.0.0.2", 443)}
    direct = {"base_url": f"https://{HOST}", "client": ("198.51.100.7", 443)}
    with TestClient(app, **via_proxy) as proxy, TestClient(app, **direct) as attacker:
        def probe(client, forwarded: str | None = None) -> int:
            return client.get("/api/v1/livez", headers={"X-Forwarded-For": forwarded} if forwarded else {}).status_code

        assert [probe(proxy, "203.0.113.1"), probe(proxy, "203.0.113.1"), probe(proxy, "203.0.113.2")] == [200, 429, 200]
        # A client that is not a trusted proxy cannot pick a new address for each request.
        assert [probe(attacker, "192.0.2.1"), probe(attacker, "192.0.2.2"), probe(attacker)] == [200, 429, 429]


# --- Network rules, configuration ------------------------------------------------------------------------------

def test_staging_answers_its_host_names_only_and_requires_a_token():
    with TestClient(create_app(memory_engine(), authenticator(), staging()), base_url=f"https://{HOST}",
                    client=("203.0.113.5", 50000)) as client:
        response = client.get("/api/v1/seasons")
        assert response.status_code == 401 and response.headers["strict-transport-security"] == "max-age=31536000"
        assert client.get("/api/v1/seasons", headers=bearer(token())).status_code == 200
        wrong_host = client.get("/api/v1/seasons", headers={**bearer(token()), "Host": "evil.example"})
        assert wrong_host.status_code == 400 and wrong_host.json()["error"]["code"] == "invalid_host"
        assert client.get("/api/v1/docs").status_code == 404 and client.get("/api/v1/openapi.json").status_code == 404


def test_on_vercel_staging_also_answers_the_deployments_own_host_names():
    vercel = {"ASA_GOLF_ALLOW_VERCEL_HOSTS": "true", "VERCEL_URL": "asa-golf-api-a1b2c3-ucd.vercel.app",
              "VERCEL_BRANCH_URL": "asa-golf-api-git-main-ucd.vercel.app", "VERCEL_PROJECT_PRODUCTION_URL": "",
              "ASA_GOLF_ENVIRONMENT": "staging", "ASA_GOLF_API_DATABASE_URL": "postgresql+psycopg://ro@db.example/x"}
    settings = ApiSettings.from_env(vercel)
    assert settings.allowed_hosts == {"asa-golf-api-a1b2c3-ucd.vercel.app", "asa-golf-api-git-main-ucd.vercel.app"}
    assert ApiSettings.from_env({**vercel, "ASA_GOLF_ALLOWED_HOSTS": HOST}).allowed_hosts == settings.allowed_hosts | {HOST}
    with TestClient(create_app(memory_engine(), authenticator(), settings),
                    base_url="https://asa-golf-api-a1b2c3-ucd.vercel.app", client=("203.0.113.5", 50000)) as client:
        assert client.get("/api/v1/seasons", headers=bearer(token())).status_code == 200
        assert client.get("/api/v1/seasons", headers={**bearer(token()), "Host": "other-project.vercel.app"}).status_code == 400
    # Without any host name from Vercel or the list, staging still refuses to start.
    empty = ApiSettings.from_env({**vercel, "VERCEL_URL": "", "VERCEL_BRANCH_URL": ""})
    with pytest.raises(ValueError, match="ASA_GOLF_ALLOW_VERCEL_HOSTS"):
        create_app(memory_engine(), authenticator(), empty)


def test_the_default_configuration_is_local_and_safe():
    settings = ApiSettings.from_env({})
    assert (settings.environment, settings.docs_enabled, settings.athlete_access) == ("local", True, False)
    assert settings.rate_limits.enabled and settings.rate_limits.rate("read") == Rate(300, 60, 100)
    assert settings.pool == PoolSettings(size=5, max_overflow=5, timeout_seconds=10.0, recycle_seconds=300,
                                         connect_timeout_seconds=10)
    assert ApiSettings.from_env(STAGING_ENV).docs_enabled is False


@pytest.mark.parametrize(("env", "message"), [
    ({"ASA_GOLF_ENVIRONMENT": "production"}, "ASA_GOLF_ENVIRONMENT"),
    ({"ASA_GOLF_ENVIRONMENT": "staging"}, "ASA_GOLF_API_DATABASE_URL"),
    ({**STAGING_ENV, "DATABASE_URL": "postgresql://owner@hunter2.example/x"}, "must not have DATABASE_URL"),
    ({"ASA_GOLF_ALLOWED_HOSTS": HOST}, "staging environment only"),
    ({"ASA_GOLF_ALLOW_VERCEL_HOSTS": "true", "VERCEL_URL": "x.vercel.app"}, "staging environment only"),
    ({"ASA_GOLF_TRUSTED_PROXIES": "10.0.0.0/8"}, "staging environment only"),
    ({"ASA_GOLF_DB_POOL_SIZE": "hunter2"}, "ASA_GOLF_DB_POOL_SIZE"),
    ({"ASA_GOLF_DB_POOL_SIZE": "500"}, "ASA_GOLF_DB_POOL_SIZE"),
    ({"ASA_GOLF_RATE_LIMIT_READ": "lots"}, "ASA_GOLF_RATE_LIMIT_READ"),
    ({"ASA_GOLF_ATHLETE_ACCESS": "maybe"}, "ASA_GOLF_ATHLETE_ACCESS"),
    ({"ASA_GOLF_LOG_LEVEL": "loud"}, "ASA_GOLF_LOG_LEVEL"),
])
def test_invalid_configuration_stops_start_up_without_echoing_values(env, message):
    with pytest.raises(ValueError, match=message) as refused:
        ApiSettings.from_env(env)
    assert "hunter2" not in str(refused.value)


def test_staging_refuses_to_run_without_authentication_hosts_or_rate_limits():
    local_auth = Authenticator.from_settings(AuthSettings())
    with pytest.raises(ValueError, match="ASA_GOLF_AUTH_MODE=oidc"):
        create_app(memory_engine(), local_auth, staging())
    for hosts in (frozenset(), frozenset({"*.example.edu"})):
        with pytest.raises(ValueError, match="ASA_GOLF_ALLOWED_HOSTS"):
            create_app(memory_engine(), authenticator(), staging(allowed_hosts=hosts))
    with pytest.raises(ValueError, match="rate limiting"):
        create_app(memory_engine(), authenticator(), staging(rate_limits=RateLimitSettings(enabled=False)))


# --- Probes, headers, errors, logs -------------------------------------------------------------------------------

def test_probes_need_no_token_and_give_no_detail(tmp_path):
    with TestClient(create_app(memory_engine(), authenticator()), **LOCAL) as client:
        assert client.get("/api/v1/livez").json() == {"status": "ok"}
        assert client.get("/api/v1/readyz").json() == {"status": "ready"}
        assert client.get("/api/v1/readyz", params={"verbose": 1}).status_code == 422
    broken = create_engine(f"sqlite:///{tmp_path / 'missing' / 'asa.db'}")
    with TestClient(create_app(broken, authenticator()), **LOCAL) as client:
        assert client.get("/api/v1/livez").status_code == 200
        not_ready = client.get("/api/v1/readyz")
        assert not_ready.status_code == 503 and not_ready.json() == {"status": "not_ready"}


def test_readiness_asks_the_database_at_most_every_two_seconds(monkeypatch):
    calls = []
    monkeypatch.setattr("asa_golf.api.routes._database_state", lambda request: calls.append(1) or "ok")
    with TestClient(create_app(memory_engine()), **LOCAL) as client:
        assert [client.get("/api/v1/readyz").status_code for _ in range(5)] == [200] * 5
    assert len(calls) == 1


def test_every_response_has_security_headers_and_a_request_id():
    with TestClient(create_app(memory_engine()), **LOCAL) as client, \
            TestClient(client.app, base_url="http://127.0.0.1:8000", client=("192.0.2.10", 1)) as remote:
        responses = [client.get("/api/v1/seasons", headers={"Origin": "https://attacker.example"}),
                     client.get("/api/v1/nothing"), client.get("/api/v1/seasons", params={"x": 1}),
                     remote.get("/api/v1/seasons")]
        assert [r.status_code for r in responses] == [200, 404, 422, 403]
        ids = [r.headers["x-request-id"] for r in responses]
        assert all(re.fullmatch(r"[0-9a-f]{32}", i) for i in ids) and len(set(ids)) == 4
        for response in responses:
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["cache-control"] == "no-store"
            assert response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
            assert "access-control-allow-origin" not in response.headers  # no CORS: browsers never call the API
            assert "strict-transport-security" not in response.headers  # local: plain HTTP on this machine
        assert [r.json()["error"]["request_id"] for r in responses[1:]] == ids[1:]


def test_unexpected_errors_are_500_without_details(monkeypatch, caplog):
    detail = "-".join(["secret", "detail", str(6 * 7)])  # built at run time, so no source line contains it

    def crash(*args, **kwargs):
        raise RuntimeError(detail)

    monkeypatch.setattr("asa_golf.api.routes.season_overview", crash)
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME), TestClient(create_app(memory_engine()), **LOCAL) as client:
        response = client.get("/api/v1/seasons")
    assert response.status_code == 500 and response.json()["error"]["code"] == "internal_error"
    assert detail not in response.text
    logged = [JsonFormatter().format(r) for r in caplog.records if r.name == LOGGER_NAME]
    crashed = [json.loads(line) for line in logged if '"unhandled_exception"' in line]
    assert crashed and crashed[0]["exception"] == "RuntimeError" and "crash" in crashed[0]["traceback"]
    assert not any(detail in line for line in logged)


def test_an_exhausted_pool_answers_503_database_busy(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'asa.db'}", pool_size=1, max_overflow=0, pool_timeout=0.2)
    Base.metadata.create_all(engine)
    with TestClient(create_app(engine), **LOCAL) as client:
        held = engine.connect()  # every connection of the pool is in use
        try:
            busy = client.get("/api/v1/seasons")
            assert busy.status_code == 503 and busy.headers["retry-after"] == "2"
            assert busy.json()["error"]["code"] == "database_busy"
            assert client.get("/api/v1/health").json()["database"] == "busy"
        finally:
            held.close()
        assert client.get("/api/v1/seasons").status_code == 200


def test_api_engines_get_the_configured_pool():
    pool = PoolSettings(size=3, max_overflow=2, timeout_seconds=4, recycle_seconds=60, connect_timeout_seconds=5)
    engine = create_api_engine("postgresql+psycopg://user:pw@127.0.0.1:1/db", pool)  # not connected
    status = engine.pool.status()
    assert "Pool size: 3" in status and engine.pool._max_overflow == 2 and engine.pool._timeout == 4
    assert engine.pool._recycle == 60 and engine.pool._pre_ping
    assert create_api_engine("sqlite://", pool).dialect.name == "sqlite"  # in memory: nothing to size


def test_concurrent_first_requests_share_one_engine(monkeypatch):
    created = []

    def slow_engine(url, pool):  # widens the window in which a race would create several engines
        time.sleep(0.05)
        created.append(url)
        return object()

    monkeypatch.setattr("asa_golf.api.database.create_api_engine", slow_engine)
    monkeypatch.setenv("ASA_GOLF_API_DATABASE_URL", "postgresql+psycopg://ro@db.example/x")
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None, owns_engine=False,
                                                                        settings=ApiSettings())))
    with ThreadPoolExecutor(max_workers=10) as pool:
        engines = list(pool.map(lambda _: get_engine(request), range(10)))
    assert len(created) == 1 and len({id(engine) for engine in engines}) == 1 and request.app.state.owns_engine


def test_access_logs_are_structured_and_never_contain_tokens(caplog, tmp_path):
    secret_token = token(sub="user_42")
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        with TestClient(create_app(memory_engine(), authenticator()), **LOCAL) as client:
            client.get("/api/v1/seasons", headers=bearer(secret_token))
        broken = create_engine(f"sqlite:///{tmp_path / 'hidden-dir' / 'asa.db'}")
        with TestClient(create_app(broken), **LOCAL) as client:
            client.get("/api/v1/seasons")
    lines = [JsonFormatter().format(r) for r in caplog.records if r.name == LOGGER_NAME]
    requests = [json.loads(line) for line in lines if '"event": "request"' in line]
    assert {k: requests[0][k] for k in ("method", "route", "status", "viewer", "client")} == {
        "method": "GET", "route": "/api/v1/seasons", "status": 200, "viewer": "user_42", "client": "127.0.0.1"}
    assert re.fullmatch(r"[0-9a-f]{32}", requests[0]["request_id"]) and requests[0]["duration_ms"] >= 0
    database = [json.loads(line) for line in lines if '"database_error"' in line]
    assert database and database[0]["error"] == "OperationalError"
    assert not any(secret_token in line or "hidden-dir" in line for line in lines)


def test_an_injected_database_outlives_each_client_session():
    engine = memory_engine()
    with Session(engine) as session:
        session.add(Season(label="2024-25", start_year=2024))
        session.commit()
    app = create_app(engine)
    for _ in range(2):  # the app disposes only engines it created itself
        with TestClient(app, **LOCAL) as client:
            assert [s["label"] for s in client.get("/api/v1/seasons").json()["data"]] == ["2024-25"]
