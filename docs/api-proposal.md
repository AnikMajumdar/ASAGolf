# ASA Golf: Analytics API

Status:
- Implemented for **local development** with FastAPI (`src/asa_golf/api/`). Not deployed; hosting is deferred.
- Read-only.
- Security design and the proposed read-only database role are in `docs/api-security.md`.

## Running it

```
uv sync --python 3.12
uv run --env-file .env python -m asa_golf.api            # http://127.0.0.1:8000 (bound to 127.0.0.1 only)
uv run pytest -q tests/test_api.py                        # API tests on an in-memory copy of the 2025 data
```

- **Documentation:** interactive docs at `http://127.0.0.1:8000/api/v1/docs`; the OpenAPI spec at `/api/v1/openapi.json`.
- **Database URL:** the API reads `ASA_GOLF_API_DATABASE_URL` (intended for a read-only role) or falls back to `DATABASE_URL`.

## Design

- **Layers:** each route has three steps:
  1. validate parameters;
  2. load records with `asa_golf.queries`, the only database code;
  3. call an `asa_golf.analytics` function, which is pure calculation, and return its model.
- **Read-only:** every request runs in a read-only transaction. There are no write routes.
- **Competitors:** they appear only as schools in team results. No competitor player data exists in the database or any response, and a test scans every response for competitor names.
- **Hole-level only:** the 2021-23 round-total dataset is separate and has no endpoints yet.

## Identifiers (natural keys)

| Entity | Key | Example |
|---|---|---|
| Season | label | `2024-25` |
| Tournament | Clippd tournament id | `234273` |
| Course | Clippd course id | `EB-USA-207`, `legacy:230332` |
| Player | database `player.id` (ingestion never recreates players) | `1` |
| Team result | (tournament id, school id, team label) | `234273`, `3540`, `A` |

Internal team-result ids are never exposed.

## Endpoints (all `GET`, prefix `/api/v1`)

| Path | Filters | Returns |
|---|---|---|
| `/health` | – | `Health`: API and database status |
| `/seasons` | – | `SeasonItem[]`: counts of tournaments, rounds, team results and roster players |
| `/tournaments` | `season` | `TournamentItem[]`: dates, venue, round and course set-up, data available, UC Davis finish |
| `/tournaments/{tournament_id}/team-results` | – | `TeamTournamentResult`: UC Davis finish, totals, rounds against the field, and the field at team level |
| `/tournaments/{tournament_id}/scorecards` | `player_id`, `round_number` | `Scorecard[]`: UC Davis rounds hole by hole, with starting hole and `play_position` (order played) |
| `/tournaments/{tournament_id}/segments` | `player_id`, `entry_type` | `SegmentAnalysis` for that event |
| `/tournaments/{tournament_id}/holes` | `player_id`, `entry_type`, `min_scores` | `HoleReport`: hole statistics and best and worst holes |
| `/courses/{course_id}/holes` | `season`, `player_id`, `entry_type`, `min_scores` | `HoleReport` pooled across events on that course |
| `/team/results` | `season` | `TeamSummary`: every tournament plus wins, top three and averages |
| `/team/scoring` | `season`, `tournament_id`, `entry_type` | `ScoringBreakdown`: par 3/4/5 scoring for all UC Davis rounds |
| `/team/segments` | `season`, `tournament_id`, `player_id`, `entry_type` | `SegmentAnalysis` across tournaments |
| `/players` | `season` | `PlayerList`: roster players with round counts, plus a side-by-side comparison |
| `/players/{player_id}/summary` | `season` | `PlayerSummaryOut`: scoring average, to par, vs field, consistency, warnings |
| `/players/{player_id}/trends` | `season` | `PlayerTrend`: rounds in date order, tournament comparisons, trend, par types |
| `/players/{player_id}/scoring` | `season`, `tournament_id` | `ScoringBreakdown` for one player (clustered by round) |

Filter values:
- `season`: `YYYY-YY`, repeatable.
- `entry_type`: `team` or `individual`.
- `player_id`: a positive integer.
- `min_scores`: 1–1000, default 5.

Changes from the original proposal:
- **Added:** `/health`, `/tournaments`, `/team/segments`, `/players/{id}/summary`, and tournament-scoped team results, scorecards, segments and holes.
- **Removed:** `/report`. The CLI `python -m asa_golf.report` still produces the combined report.

## Responses

Every success response is an envelope:

```json
{"data": {...}, "meta": {"filters": {"season": ["2024-25"]}, "data_version": "2026-12-18T22:07:20Z", "generated_at": "..."}}
```

- **`data_version`:** the latest ingestion time. A response can be cached until it changes.
- **Statistics:** each is an `Estimate`, `Proportion`, `PairedComparison`, `Coefficient`, `SpreadEstimate`, `Difference` or `Trend`. Each carries `n`, `n_clusters`, `status` (`ok`, `insufficient`, `no_data`) and `warnings`.
  - Intervals need at least 3 independent clusters.
  - Clients must show sample sizes, and should not draw an interval unless `status` is `ok`.
- **Formats:** rates are proportions from 0 to 1, dates are ISO 8601, and scores to par are signed numbers.

## Errors

Every error has one shape and never contains database details:

```json
{"error": {"code": "player_not_found", "message": "no UC Davis roster player with id 999"}}
```

| Status | Codes |
|---|---|
| 404 | `player_not_found`, `tournament_not_found`, `course_not_found`, `team_result_not_found`, `not_found` |
| 405 | `method_not_allowed` (any write method) |
| 422 | `invalid_season`, `invalid_request` (with `details`: location, message, type) |
| 503 | `database_not_configured`, `database_unavailable` |

When the filters are valid but select nothing, the response is 200 with empty lists or `status: "no_data"` estimates, not an error.

## Example (local, against the 2024-25 data)

`GET /api/v1/tournaments/234273/team-results` returns:
- UC Davis finished 2nd of 9 with 881 (+17).
- That was 18.6 strokes better than the other schools' average total.
- Per round against the other teams' average: −9.2, +4.4 and −13.8.

`GET /api/v1/team/segments?season=2024-25` returns:
- The raw finish-minus-start is −0.178 per hole.
- The within-hole estimate is −0.749 (95% CI −1.609 to +0.112), from 2 holes and 30 scores.

## Not yet done

- **Authentication:** the `current_viewer` hook is in place. See `docs/api-security.md`.
- **Deployment, HTTPS, CORS and rate limiting:** to follow after the hosting decision.
- **Round-total endpoints:** for the 2021-23 dataset, once its schema is approved and loaded.
