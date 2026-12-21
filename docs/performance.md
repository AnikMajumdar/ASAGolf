# ASA Golf: API Performance

Measured 2026-12-20 on the local API against Neon, through the read-only role, with `scripts/bench_api.py` (median
of 7 requests per route after a warm-up).

## Where the time goes

Every SQL statement is one network round trip to Neon, about 60 ms from the development machine. Query time
inside PostgreSQL is negligible at this data size, so latency is set by the number of round trips:
- **Fixed cost per request:** the connection pre-ping, `BEGIN` and `ROLLBACK`.
- **Variable cost:** one round trip per statement.

## Changes (Sprint 5)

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
- **No caching:** a response cache keyed by `data_version` would be safe only once load history is live on Neon
  and every change goes through a loader. It is not added.

## Results (18 routes that existed before Sprint 5)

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

Once migration `c364d60a1537` and its grant are applied on Neon, every route takes one more statement, for the load
history. Until then the API detects that it cannot read the table, in the same statement that reads the
ingestion time.
