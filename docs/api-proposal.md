# ASA Golf: Analytics API Contract (v1.1)

Status (2026-12-18):
- Implemented for **local development** with FastAPI (`src/asa_golf/api/`). It is not deployed; deployment requirements are in `docs/deployment.md`.
- Read-only, served only to requests made on the same machine.
- Authentication and the read-only database role are in `docs/api-security.md`.

This is the contract the future dashboard consumes; it should read data only through these routes, never from database tables. Version 1.1 only adds routes and fields to 1.0.

## Running it

```
uv sync --python 3.12
uv run --env-file .env python -m asa_golf.api            # http://127.0.0.1:8000 (bound to 127.0.0.1 only)
uv run pytest -q tests/test_api.py tests/test_api_auth.py # API tests on in-memory copies of the data
```

- **Documentation:** interactive docs at `http://127.0.0.1:8000/api/v1/docs`; the OpenAPI spec at `/api/v1/openapi.json`.
- **Database:** the API reads `ASA_GOLF_API_DATABASE_URL` (meant for the read-only role), falling back to `DATABASE_URL` locally.
- **Authentication:** `ASA_GOLF_AUTH_MODE=local` (default) needs no credentials. `oidc` needs `Authorization: Bearer <access token>` with the `coach` or `analyst` role.

## Design

- **Layers:** each route has three steps:
  1. validate parameters;
  2. load records with `asa_golf.queries`, the only database code;
  3. call an `asa_golf.analytics` function, which is pure calculation, and return its model.
- **Read-only:** every request runs in a read-only transaction, and there are no write routes.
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

| Path | Filters | Returns |
|---|---|---|
| `/health` | – | `Health`: API and database status |
| `/seasons` | – | `SeasonItem[]`: counts of both datasets and `data_granularity` |
| `/tournaments` | `season` | `TournamentItem[]`: hole-level tournaments with dates, venue, round and course set-up, and the UC Davis finish |
| `/tournaments/{tournament_id}/team-results` | – | `TeamTournamentResult`: UC Davis finish, totals, rounds against the field, and the field at team level |
| `/tournaments/{tournament_id}/scorecards` | `player_id`, `round_number` | `Scorecard[]`: UC Davis rounds hole by hole, with starting hole and `play_position` (order played) |
| `/tournaments/{tournament_id}/segments` | `player_id`, `entry_type` | `SegmentAnalysis` for that event |
| `/tournaments/{tournament_id}/holes` | `player_id`, `entry_type`, `min_scores` | `HoleReport`: hole statistics and best and worst holes |
| `/courses/{course_id}/holes` | `season`, `player_id`, `entry_type`, `min_scores` | `HoleReport` pooled across events on that course |
| `/team/results` | `season` | `TeamSummary`: every hole-level tournament plus wins, top three and averages |
| `/team/scoring` | `season`, `tournament_id`, `entry_type` | `ScoringBreakdown`: par 3/4/5 scoring for all UC Davis rounds |
| `/team/segments` | `season`, `tournament_id`, `player_id`, `entry_type` | `SegmentAnalysis` across tournaments |
| `/players` | `season` | `PlayerList`: roster players with hole-level and historical counts, plus a side-by-side comparison of hole-level rounds |
| `/players/{player_id}/summary` | `season` | `PlayerSummaryOut`: hole-level scoring average, to par, vs field (team-score proxy), consistency, warnings, plus historical counts |
| `/players/{player_id}/trends` | `season` | `PlayerTrend`: hole-level rounds in date order, tournament comparisons, trend, par types |
| `/players/{player_id}/scoring` | `season`, `tournament_id` | `ScoringBreakdown` for one player (clustered by round) |
| `/historical/events` | `season` | `HistoricalEventItem[]`: official-PDF events with provenance, review status, field size and UC Davis finish |
| `/historical/events/{event_id}` | – | `HistoricalEventDetail`: every team row (team level), UC Davis player results and `unresolved_entries` |
| `/historical/players/{player_id}` | `season` | `HistoricalPlayerOut`: a roster player's round-total results and a `RoundTotalSummary` |

Filter values:
- `season`: `YYYY-YY`, repeatable.
- `entry_type`: `team` or `individual`.
- `player_id`: a positive integer.
- `min_scores`: 1–1000, default 5.
- `round_number`: 1–10.
- `event_id`: `YYYY-MM-DD-` followed by lowercase letters, digits and hyphens.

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
{"data": {...}, "meta": {"filters": {"season": ["2024-25"]}, "data_version": "2026-12-18T22:07:20Z", "generated_at": "..."}}
```

- **`data_version`:** the latest time a new source document was ingested.
  - It changes when a new Clippd page or official PDF is loaded.
  - It does not change when an existing document is re-loaded with different results, for example after a review decision. Refresh cached data after any load.
  - A load-history table that would close this gap is deferred.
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
| 401 | `not_authenticated`, `invalid_token` (`oidc` mode; with `WWW-Authenticate: Bearer`) |
| 403 | `local_only` (request not made on this machine), `forbidden` (no role that may read) |
| 404 | `player_not_found`, `tournament_not_found`, `course_not_found`, `team_result_not_found`, `historical_event_not_found`, `not_found` |
| 405 | `method_not_allowed` (any write method) |
| 422 | `invalid_season`, `invalid_request` (with `details`: location, message, type) |
| 503 | `database_not_configured`, `database_unavailable`, `authentication_unavailable` |

When the filters are valid but select nothing, the response is 200 with empty lists or `status: "no_data"` estimates, not an error. An empty database behaves the same way.

## Examples (local, against the Neon data)

- `GET /api/v1/tournaments/234273/team-results`: UC Davis finished 2nd of 9 with 881 (+17), 18.6 strokes better than the other schools' average total.
- `GET /api/v1/seasons`: 2021-22 shows 10 historical events and `data_granularity: "round_totals"`; 2024-25 shows 2 tournaments and `"hole_level"`.
- `GET /api/v1/historical/events/2022-02-28-gunrock-invitational`: Sacramento State has `total_strokes: 866`, `rounds_sum: 865` and `total_minus_rounds: 1`, flagged `source_discrepancy`.

## Not yet done

- **Deployment:** hosting, HTTPS, CORS, rate limiting and the remaining items in `docs/deployment.md`.
- **Athlete access:** the `player` role is refused until the project manager decides how athletes see their own data.
- **Historical team analytics:** no summary statistics across historical events yet, such as average finish or strokes against the field; the per-event data is served.
- **Load history:** for an exact `data_version`.
