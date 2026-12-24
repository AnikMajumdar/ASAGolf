# ASA Golf: API Performance

Two kinds of measurement:
- **Load tests (Sprint 6):** many concurrent users against a controlled local test environment, never Neon.
- **Per-route benchmark (Sprint 5):** latency and SQL statements per route against Neon, through the read-only role,
  with `scripts/bench_api.py`.

## Load tests (2026-12-22)

### Method

- **Tool:** k6 2.4, script `scripts/load/api-load.js`. Each virtual user requests a weighted mix of the 13 routes
  the dashboard calls (catalog, timeline, players, a player's summary and trends, historical events, an event's
  detail, holes, scorecards), then waits about `THINK` seconds. A second scenario samples the database pool once a
  second through `/api/v1/admin/runtime`.
- **System under test:** one API instance, as the staging plan uses: `python -m asa_golf.api`, uvicorn with one
  worker, the default pool (5 + 5 overflow), on a MacBook (Apple silicon). The database is PostgreSQL 18.7 on the
  same machine, built from the repository's own sources (`scripts/build_e2e_db.py`, the same data as Neon). The
  API reads it through the read-only role created from `docs/security.md`, with its 10-connection limit.
- **Not Neon:** no load test ever runs against Neon or a shared deployment. Neon adds about 60 ms per SQL round trip
  from the development machine (below), so absolute latencies in staging will be higher. Throughput limits come
  from the API's CPU, which these tests measure.
- **Rate limits:** off for the capacity scenarios (all virtual users share the one local identity), on with the
  defaults for the rate-limit scenario.

Commands (start the API as above, then):

```
k6 run -e API_URL=http://127.0.0.1:8765 -e VUS=5  -e DURATION=60s -e THINK=1   scripts/load/api-load.js   # baseline
k6 run -e API_URL=http://127.0.0.1:8765 -e VUS=25 -e DURATION=60s -e THINK=0   scripts/load/api-load.js   # higher load
```

### Results

| Scenario | Requests | Throughput | p50 | p95 | p99 | Max | Errors | Pool in use (max) |
|---|---|---|---|---|---|---|---|---|
| Baseline: 5 users, about 1 s between requests | 366 | 6.0/s | 9 ms | 25 ms | 47 ms | 186 ms | 0% | 1 connection |
| Higher load: 25 users, no pause | 12,008 | 199/s | 128 ms | 214 ms | 264 ms | 445 ms | 0% | 10 (5 overflow) |
| Rate limits on: 10 workers as one user, no pause, 30 s | 60,739 | 1,995/s | 4.5 ms | 6 ms | 10 ms | 126 ms | — | 1 |
| Database stopped for 15 s: 10 users, 60 s | 1,239 | 20/s | 7 ms | 21 ms | 41 ms | 134 ms | 22% `503` | 2 |

- **Baseline:** five people using the dashboard at once is far below capacity. Every request succeeded.
- **Higher load:** one instance answers about 200 requests a second; beyond that, requests queue (latency grows,
  nothing fails). The pool reached its cap of 10 connections, the read-only role's limit, without a single
  `database_busy`. The dashboard's real load is a few requests a second at most.
- **Rate limits:** 346 requests were allowed and 60,393 refused with `429` and `Retry-After` (every one carried it).
  The configured limits allow at most 350 in this window: burst 100 plus 300 a minute for `read`, and burst 40
  plus 120 a minute for `expensive`. Refusals take about 5 ms and never touch the database (pool use stayed at 1),
  so a flood from one user cannot reach the database.
- **Database outage:** while PostgreSQL was down (15 s), requests that needed it failed fast with
  `503 database_unavailable`: no hangs and no `500`. The first success came within a second of the database's
  return, without restarting the API (the pool's pre-ping replaces dead connections).

### Targets for staging

| Measure | Target | Basis |
|---|---|---|
| p95 latency, normal use | under 1 s against Neon | about 60 ms per SQL round trip, 2 to 6 round trips per route (below) |
| Error rate, normal use | under 0.1% (excluding `429`) | 0% measured |
| Throughput | 20 requests a second sustained | 10 times the expected peak; 199/s measured locally |
| Rate-limit enforcement | never more than the configured limits | 346 of at most 350 |
| Recovery after a database outage | under 5 s after the database returns | about 1 s measured |

Neon's free compute suspends after 5 minutes without queries; the first request afterwards waits for it to resume
(a few hundred milliseconds to a few seconds). That is not counted in the targets above.

## Per-route benchmark against Neon (Sprint 5)

Measured 2026-12-20 on the local API against Neon, through the read-only role, with `scripts/bench_api.py` (median
of 7 requests per route after a warm-up).

### Where the time goes

Every SQL statement is one network round trip to Neon, about 60 ms from the development machine. Query time
inside PostgreSQL is negligible at this data size, so latency is set by the number of round trips:
- **Fixed cost per request:** the connection pre-ping, `BEGIN` and `ROLLBACK`.
- **Variable cost:** one round trip per statement.

### Changes (Sprint 5)

- **Read-only transactions without an extra statement:** sessions use psycopg's read-only mode, so
  `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY` replaces `BEGIN` plus `SET TRANSACTION READ ONLY`. It also
  gives every statement of a request the same snapshot.
- **Fewer statements:**
  - counts as correlated subqueries in one statement (seasons, players, tournaments, historical events);
  - rows and their rounds in one outer join (team results, historical events, event detail, player results);
  - a single-query player lookup instead of loading every player;
  - the data-version inputs in one statement.
- **Indexes:** `round_score(player_id)`, `hist_player_result(player_id)` and `tournament(season_id)` (migration
  `c364d60a1537`). They change nothing measurable at today's sizes, where PostgreSQL scans the small tables
  anyway; they keep player and season lookups fast as the data grows.
- **No caching** (reviewed again in Sprint 6, `docs/decisions/ADR-004-rate-limiting.md`): a response cache keyed by
  `data_version` would still need one round trip to read the version, the data are small, and the load tests show
  no need. It is not added.

### Results (18 routes that existed before Sprint 5)

| Route | Statements before | after | ms before | after |
|---|---|---|---|---|
| `/health` | 2 | 1 | 309 | 243 |
| `/seasons` | 10 | 2 | 799 | 308 |
| `/tournaments` | 8 | 4 | 690 | 432 |
| `/players` | 6 | 3 | 586 | 386 |
| `/players/{id}/summary` | 10 | 5 | 841 | 515 |
| `/players/{id}/trends` | 8 | 4 | 705 | 450 |
| `/players/{id}/scoring` | 6 | 3 | 579 | 377 |
| `/team/results` | 4 | 2 | 448 | 312 |
| `/team/scoring` | 3 | 2 | 404 | 334 |
| `/team/segments` | 3 | 2 | 397 | 331 |
| `/tournaments/{id}/team-results` | 8 | 4 | 690 | 435 |
| `/tournaments/{id}/segments` | 7 | 4 | 638 | 449 |
| `/tournaments/{id}/holes` | 7 | 4 | 636 | 452 |
| `/tournaments/{id}/scorecards` | 7 | 4 | 640 | 453 |
| `/courses/{id}/holes` | 4 | 3 | 460 | 393 |
| `/historical/events` | 8 | 3 | 694 | 374 |
| `/historical/events/{id}` | 15 | 6 | 1,122 | 564 |
| `/historical/players/{id}` | 8 | 4 | 694 | 437 |
| **Total** | **124** | **60** | **11,332** | **7,244** (36% less) |

The new routes take 3 to 5 statements: `/dataset` 3, `/historical/players` 3, `/team/timeline` 5.

Since migration `c364d60a1537` and its grant were applied on Neon (2026-12-21), every enveloped route takes one more
statement, for the load history.
