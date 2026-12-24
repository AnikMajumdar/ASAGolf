# ADR-004: Rate limiting, load protection and caching

- **Status:** Accepted (Sprint 6 engineering decision within the approved scope).
- **Date:** 2026-12-22

## Context

The API will run on free tiers, where one runaway client or a scripted flood can exhaust a monthly allowance or the database's connections. Authenticated routes know who the caller is; unauthenticated requests and bad tokens are known only by client address. Staging starts with one instance; more may come later.

## Problem

How do we limit load per user and per address, consistently, without building distributed infrastructure the project does not need?

## Options considered

1. **In-app token buckets in memory**, per identity and request class, with each instance enforcing its share when there are several.
2. **A shared store** (Redis) for exact global limits across instances: one more service to run, secure and pay for.
3. **Only the host's or a CDN's rate limiting:** per address only, nothing per user, and usually not on free plans.
4. **No limits** (rely on the pool): a flood then reaches the database before anything refuses it.

## Decision

Option 1 (`asa_golf/api/ratelimit.py`):
- **Classes:**
  - per user: `read` 300/min (burst 100), `expensive` 120/min (burst 40), `admin` 30/min (burst 10);
  - per client address: `unauthenticated` 60/min (burst 20), and rejected tokens 10/min (burst 5).
  - A user's limits apply on every instance they reach. All of it is configurable through the environment.
- **Keys:** class and identity only, never the URL, so parameters cannot bypass a limit.
- **Refusal:** `429 rate_limited` with `Retry-After`. Successful responses carry `X-RateLimit-Limit` and `X-RateLimit-Remaining`.
- **Client address:** from `X-Forwarded-For` only through trusted proxies, read from the right.
- **Several instances:** `ASA_GOLF_RATE_LIMIT_INSTANCES` divides each limit, which is consistent when the load balancer spreads requests evenly. A shared store can replace the memory store behind the same interface if exact limits are ever needed.
- **The database side:** a bounded pool (exhaustion answers `503 database_busy`), the role's 10 s statement timeout and 10-connection limit, and readiness checks cached for 2 s.
- **Staging** refuses to start with rate limiting off.

### Caching

Evaluated and **not added**:
- Responses depend on the caller's permissions.
- The data are small, and the API answers about 200 requests a second on one instance (`docs/performance.md`).
- A `data_version`-keyed cache would still need one database round trip per request.

If ever needed: cache per route and parameters after authorization, keyed by `data_version` (which changes only when a load changes the data), never across users for personalized routes, and fall back to the database if the cache fails.

## Consequences

- **Verified:** a flood from one user cannot reach the database. In the load test, about 60,000 of 60,739 requests were refused in about 5 ms each, the pool stayed at 1 connection, and the 346 allowed requests matched the configured limits (at most 350).
- **Memory:** limits live in memory. A restart refills every bucket, and the limits are approximate across several instances.
- **Behind a shared proxy:** without trusted-proxy settings, all unauthenticated traffic shares one address budget. Signed-in users are unaffected.

## Alternatives rejected

- **Redis now:** an extra service for one instance.
- **Host-only limits:** not available on free plans, and blind to users.
- **No limits.**
