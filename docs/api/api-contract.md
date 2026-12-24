# ASA Golf: Analytics API Contract (v1.4)

Status (2026-12-24):
- Implemented with FastAPI (`src/asa_golf/api/`). Read-only.
- **Local environment** (the default): runs on a developer's machine and answers that machine only.
- **Staging environment:** deployed on Vercel at https://asa-golf-api.vercel.app (`docs/deployment.md`).
- Authentication, roles, the access-control matrix and the database role are in `docs/security.md`; configuration in `docs/operations.md`.

This is the contract the dashboard (`frontend/`) consumes; it reads data only through these routes, never from database tables. The dashboard calls the API from its server and generates its TypeScript types from `/api/v1/openapi.json` (`scripts/export_openapi.py`, `npm run gen:api`); CI fails when they drift. Versions 1.1 to 1.3 only add routes, fields, parameters and error codes, except that 1.2 refuses unknown query parameters (see below).

## Running it

```
uv sync --python 3.12
uv run --env-file .env python -m asa_golf.api            # http://127.0.0.1:8000 (bound to 127.0.0.1 only)
uv run pytest -q tests/test_api*.py                       # API tests on in-memory copies of the data
```

- **Documentation:** interactive docs at `http://127.0.0.1:8000/api/v1/docs`; the OpenAPI spec at `/api/v1/openapi.json` (both off in staging).
- **Database:** the API reads `ASA_GOLF_API_DATABASE_URL` (the read-only role), falling back to `DATABASE_URL` in the local environment only.
- **Authentication:** `ASA_GOLF_AUTH_MODE=local` (default) needs no credentials. `oidc` needs `Authorization: Bearer <access token>`, and each route needs a permission that the token's roles grant (`docs/security.md`, "Access-control matrix").

## Design

- **Layers:** each route has three steps:
  1. validate parameters;
  2. load records with `asa_golf.queries`, the only database code;
  3. call an `asa_golf.analytics` function, which is pure calculation, and return its model.
- **Read-only:** every request runs in one read-only transaction (`REPEATABLE READ`, so all its statements see the same snapshot), and there are no write routes.
- **Competitors:** they appear only as schools in team results. No competitor player data exists in the database or any response; tests scan every response for competitor names.
- **Two datasets, never mixed:**
  - Hole-level data (Clippd, 2024-25 so far) feeds every hole, segment and par-type statistic.
  - Round totals (the official 2021-22 and 2022-23 PDFs) are served only under `/historical` and are labelled `data_granularity: "round_totals"`.
- **Held identities:** UC Davis results printed for someone not on that season's official roster (Linette Jun, Alexandra Tomita) appear only in an event's `unresolved_entries`, with `identity_status: "held"`. They have no player id and are never in player lists, summaries or statistics.

## Identifiers (natural keys)

| Entity | Key | Example |
|---|---|---|
| Season | label | `2024-25` |
| Tournament (hole-level) | Clippd tournament id | `234273` |
| Course | Clippd course id | `EB-USA-207`, `legacy:230332` |
| Historical event | slug: start date and schedule name | `2022-10-21-stanford-intercollegiate` |
| Player | database `player.id` (ingestion never recreates players) | `1` |
| Team result | (tournament id, school id, team label) | `234273`, `3540`, `A` |
| Historical team row | (event id, listing order in the PDF) | `2023-02-27-the-causeway-invitational`, `3` |

Internal row ids are never exposed.

## Endpoints (all `GET`, prefix `/api/v1`)

System routes return a plain object; data routes return the envelope described under "Responses".

| Path | Filters | Returns |
|---|---|---|
| `/livez` | – | `Probe` `{"status": "ok"}`: liveness. **No token**; never touches the database (use it for host health checks and uptime monitors) |
| `/readyz` | – | `Probe`: `ready`, or `503 not_ready` when the database does not answer. **No token**; no detail; cached for 2 seconds |
| `/me` | – | `Me`: the caller's id, roles and effective permissions from the verified token, `athlete_access`, and `player_id` (athletes) |
| `/admin/runtime` | – | `Runtime` (`admin` role): API version, environment, auth mode, database pool use, rate limits per instance, uptime. No secrets |
| `/health` | – | `Health`: API and database status (`ok`, `unavailable`, `not_configured`, `busy`) |
| `/dataset` | – | `DatasetStatus`: `data_version`, what it is based on, the latest loads, and `coverage` (every season from the first with data to the current one, with the seasons that have none) |
| `/seasons` | – | `SeasonItem[]`: counts of both datasets and `data_granularity` |
| `/tournaments` | `season`, `order`, `limit`, `offset` | `TournamentItem[]`: hole-level tournaments with dates, venue, round and course set-up, the UC Davis finish and `data_quality` notes |
| `/tournaments/{tournament_id}/team-results` | – | `TeamTournamentResult`: UC Davis finish, totals, rounds against the field, and the field at team level |
| `/tournaments/{tournament_id}/scorecards` | `player_id`, `round_number` | `Scorecard[]`: UC Davis rounds hole by hole, with starting hole and `play_position` (order played) |
| `/tournaments/{tournament_id}/segments` | `player_id`, `entry_type` | `SegmentAnalysis` for that event |
| `/tournaments/{tournament_id}/holes` | `player_id`, `entry_type`, `min_scores` | `HoleReport`: hole statistics and best and worst holes |
| `/courses/{course_id}/holes` | `season`, `player_id`, `entry_type`, `min_scores` | `HoleReport` pooled across events on that course |
| `/team/results` | `season` | `TeamSummary`: every hole-level tournament plus wins, top three and averages |
| `/team/timeline` | `season`, `dataset`, `order`, `limit`, `offset` | `TeamTimeline`: every UC Davis team result of both datasets on one timeline (team level), per-season and overall summaries, and the methodology |
| `/team/scoring` | `season`, `tournament_id`, `entry_type` | `ScoringBreakdown`: par 3/4/5 scoring for all UC Davis rounds |
| `/team/segments` | `season`, `tournament_id`, `player_id`, `entry_type` | `SegmentAnalysis` across tournaments |
| `/players` | `season` | `PlayerList`: roster players with hole-level and historical counts, plus a side-by-side comparison of hole-level rounds |
| `/players/{player_id}/summary` | `season` | `PlayerSummaryOut`: hole-level scoring average, to par, vs field (team-score proxy), consistency, warnings, plus historical counts |
| `/players/{player_id}/trends` | `season` | `PlayerTrend`: hole-level rounds in date order, tournament comparisons, trend, par types |
| `/players/{player_id}/scoring` | `season`, `tournament_id` | `ScoringBreakdown` for one player (clustered by round) |
| `/historical/events` | `season`, `order`, `limit`, `offset` | `HistoricalEventItem[]`: official-PDF events with provenance, review status, field size and UC Davis finish |
| `/historical/events/{event_id}` | – | `HistoricalEventDetail`: every team row (team level), UC Davis player results and `unresolved_entries` |
| `/historical/players` | `season`, `limit`, `offset` | `HistoricalPlayerItem[]`: roster players with round-total results, each with a `RoundTotalSummary` |
| `/historical/players/{player_id}` | `season` | `HistoricalPlayerOut`: a roster player's round-total results and a `RoundTotalSummary` |

Filter values:
- `season`: `YYYY-YY`, repeatable.
- `entry_type`: `team` or `individual`.
- `player_id`: a positive integer.
- `min_scores`: 1–1000, default 5.
- `round_number`: 1–10.
- `event_id`: `YYYY-MM-DD-` followed by lowercase letters, digits and hyphens.
- `dataset`: `hole_level` or `round_totals`; both when omitted.
- `order`: `asc` (oldest first, the default) or `desc`.
- `limit`: 1–500, default 100. `offset`: 0 or more, default 0. Paged responses carry `meta.pagination` (`limit`, `offset`, `total`, `returned`).
- Any other query parameter is refused with `422 unknown_parameter`, so a misspelt filter cannot silently return unfiltered data.

### What changed in v1.4 (2026-12-24, Sprint 8)

- **Open registration:** a new role, `member` (the standard registered user), reads what `coach` and `analyst` read: `read:team`, `read:players`, `read:operations`. With `ASA_GOLF_OIDC_DEFAULT_ROLE=member`, every verified token carries it on top of its own roles, so a new account reads the golf data without anyone granting a role. `admin` can never be the default.
- **`/me`:** `roles` may now include `member`. No route, parameter or response shape changed.
- **Default roles (2026-12-24):** `ASA_GOLF_OIDC_DEFAULT_ROLE` may also be `member,admin`, which makes every signed-in account an administrator (production, by the project manager's temporary decision). `admin` is never a default without `member`.

### What changed in v1.3 (2026-12-22, Sprint 6)

- **New routes:** `/livez`, `/readyz` (both without a token), `/me` and `/admin/runtime`.
- **Access:** every route has one access rule; roles are `admin`, `coach`, `analyst` and `athlete`, and `player` is still accepted as the athlete role's old name. Athletes are refused until approved.
- **Rate limits:** `429 rate_limited` with `Retry-After`. Successful responses carry `X-RateLimit-Limit` and `X-RateLimit-Remaining`.
- **Every response** carries `X-Request-ID`; errors repeat it as `error.request_id`.
- **New errors:** `400 invalid_host` (staging), `500 internal_error`, `503 database_busy` (with `Retry-After`).
- **Headers:** security headers on every response (`docs/security.md`), including `Cache-Control: no-store`.

### What changed in v1.2 (2026-12-20)

- **New routes:** `/dataset`, `/team/timeline` and `/historical/players`.
- **`data_version`** now comes from the load history (below), so a reload that changes data moves it and an identical reload does not.
- **Paging and order** on `/tournaments`, `/historical/events`, `/historical/players` and `/team/timeline`. The defaults return what 1.1 returned.
- **`TournamentItem.data_quality`:** documented, unresolved discrepancies, such as the Royal Ka'anapali yardage (stored 5,993; recap 6,013). The stored value is unchanged.
- **Unknown query parameters** are refused (`422 unknown_parameter`). This is the only change that can reject a request 1.1 accepted.
- **Faster:** about half the database statements per request (benchmark in `docs/performance.md`).

### Team timeline

- **One team-level view of both datasets.** Each event gives the finish, field size, finish percentile, totals, and per round the UC Davis strokes, the other teams' mean and the difference (`strokes_vs_field`, negative is better). Both datasets use the same calculation (`asa_golf.analytics.team`).
- **Team level only:** `strokes_vs_field` compares team totals. It is not a player-versus-field statistic.
- **Round totals:** historical team rounds have no par (`to_par: null`), because the PDFs do not print how many scores count. Values are as printed; a printed total that disagrees with its rounds is listed in `data_quality`, not corrected.
- **Summaries:** per season and overall, with each event as one independent unit. An interval needs 3 events; the two 2024-25 events give `status: "insufficient"` and no interval.
- **Paging** applies to `events` only. `seasons` and `overall` always cover every event that matches the filters.
- **Gaps:** seasons with no events are absent from `seasons`; `/dataset` lists them under `coverage.missing_seasons`.

### What changed in v1.1 (2026-12-18)

- **`SeasonItem`:** adds `historical_events`, `historical_team_results`, `historical_player_rounds` and `data_granularity` (`hole_level`, `round_totals`, `both` or `none`). Before this, 2021-22 and 2022-23 looked empty.
- **`PlayerItem` and `PlayerSummaryOut`:** add `historical_events` and `historical_rounds`. The hole-level statistics are unchanged and never include round totals.
- **`PlayerTrend`:** adds `field_basis` (`team_score_proxy` when a field baseline is used), with a warning that it is not a true field scoring average.
- **New routes:** the three `/historical` routes.

### Historical responses

- **Printed vs derived:** every value is as printed in the official PDF, except fields documented as derived.
  - `HistoricalTeamRow.rounds_sum` is the sum of the printed rounds.
  - `total_minus_rounds` is the printed total minus that sum. It is non-zero only for a source discrepancy, and such a row also has `review_status: "source_discrepancy"` and a `review_note`. For example, Gunrock 2022's Sacramento State has a printed total of 866, rounds that add to 865, and `total_minus_rounds: 1`.
- **Missing values:** a total that the PDF does not print is `null`, for example in the single-round Causeway 2023. Nothing is imputed.
- **Clippd link:** `clippd_school_id` is set only when the printed name matches one Clippd team unambiguously. The two "California" rows at Causeway 2023 are told apart by `listing_order` and linked to no Clippd team.
- **Review status:** `review_status: "reviewed"` means the event was loaded under the project manager's decisions, which `review_note` lists.
- **Summary statistics:** `RoundTotalSummary` treats each event as one independent cluster. An interval appears only from three events, and averages to par use only events with a usable par.

## Responses

Every success response is an envelope:

```json
{"data": {...}, "meta": {"filters": {"season": ["2024-25"]}, "data_version": "2026-12-18T22:07:20Z", "generated_at": "...",
          "pagination": {"limit": 100, "offset": 0, "total": 17, "returned": 17}}}
```

`pagination` is present on paged lists only.

- **`data_version`:** when the data last changed.
  - Every loader run is recorded in `data_load` (`asa_golf/loads.py`) with its status: `succeeded`, `partial` (some sources not loaded, for example pending review), `failed` or `running`.
  - A load counts as a change only when a fingerprint of the stored content differs from the previous recorded version. Identical reloads, including a full re-ingest that recreates round ids, change nothing; failed loads roll back and change nothing.
  - `data_version` is the finish time of the latest load that changed data, or the latest ingestion for data loaded before load history existed. `/dataset` says which (`version_basis`).
  - A change made by hand, outside a loader, is detected and recorded by the next load (`drift`). Until then `data_version` does not see it, so run a load (even an identical one) after any manual change.
  - If the table is missing or the database role cannot read it, the API falls back to the latest ingestion and says so (`load_history_available: false`). On Neon the migration and grant were applied on 2026-12-21; until the next load changes data, `version_basis` stays `source_documents`.
- **Statistics:** each is an `Estimate`, `Proportion`, `PairedComparison`, `Coefficient`, `SpreadEstimate`, `Difference` or `Trend`. Each carries `n`, `n_clusters`, `status` (`ok`, `insufficient`, `no_data`) and `warnings`.
  - Intervals need at least 3 independent clusters.
  - Clients must show sample sizes, and should not draw an interval unless `status` is `ok`.
- **Formats:** rates are proportions from 0 to 1, dates are ISO 8601, and scores to par are signed numbers.

## Errors

Every error has one shape and never contains database details or exception text:

```json
{"error": {"code": "player_not_found", "message": "no UC Davis roster player with id 999", "request_id": "7ab6fcece52c40d1bef011de7afc35e7"}}
```

| Status | Codes |
|---|---|
| 400 | `invalid_host` (staging: the `Host` is not an allowed host name) |
| 401 | `not_authenticated`, `invalid_token` (`oidc` mode; with `WWW-Authenticate: Bearer`) |
| 403 | `local_only` (local environment: request not made on this machine), `forbidden` (the roles do not allow this route; athletes while athlete access is off) |
| 404 | `player_not_found`, `tournament_not_found`, `course_not_found`, `team_result_not_found`, `historical_event_not_found`, `not_found` |
| 405 | `method_not_allowed` (any write method) |
| 422 | `invalid_season`, `invalid_request` (with `details`: location, message, type), `unknown_parameter` (lists the accepted parameters) |
| 429 | `rate_limited` (with `Retry-After`, in seconds) |
| 500 | `internal_error` (no details; quote the request id) |
| 503 | `database_not_configured`, `database_unavailable`, `database_busy` (with `Retry-After`), `authentication_unavailable` |

When the filters are valid but select nothing, the response is 200 with empty lists or `status: "no_data"` estimates, not an error. An empty database behaves the same way.

## Examples (local, against the Neon data)

- `GET /api/v1/tournaments/234273/team-results`: UC Davis finished 2nd of 9 with 881 (+17), 18.6 strokes better than the other schools' average total.
- `GET /api/v1/seasons`: 2021-22 shows 10 historical events and `data_granularity: "round_totals"`; 2024-25 shows 2 tournaments and `"hole_level"`.
- `GET /api/v1/historical/events/2022-02-28-gunrock-invitational`: Sacramento State has `total_strokes: 866`, `rounds_sum: 865` and `total_minus_rounds: 1`, flagged `source_discrepancy`.
- `GET /api/v1/team/timeline`: 19 events (17 round-total, 2 hole-level). 2021-22 has 10 events, so its averages have intervals; 2024-25 has 2, so they do not.
- `GET /api/v1/dataset`: `coverage.missing_seasons` lists 2023-24 and every season after 2024-25 up to the current one.

## Not yet done

- **Deployment:** the hosting decision and the remaining items in `docs/deployment.md`.
- **Athlete access:** the `athlete` role is refused until the project manager decides what athletes may see; the mechanism (own-record routes, the verified `player_id` claim) is in place.
- **Historical player analytics** beyond round-total averages: hole-level statistics do not exist for those seasons.
