# ASA Golf: Proposed Analytics API

Status: proposal only. Nothing here is implemented, and no web framework has been added. Adding one needs approval.

## Approach

- **Responses:** the API returns the analytics engine's result models, serialized with `model_dump(mode="json")`. The engine stays free of web code; the API is a thin layer that does three things:
  1. parse filters;
  2. load records with `asa_golf.queries`;
  3. call an `asa_golf.analytics` function and return its result.
- **Framework:** FastAPI is the natural fit, because the result models are already Pydantic. Serving static JSON files produced by `python -m asa_golf.report --format json` also works. Its trade-off is no per-request filtering.
- **Read-only:** use a separate Neon role with SELECT rights only. The frontend never receives database credentials.
- **Versioning:** all routes are under `/api/v1`.

## Identifiers

| Entity | Identifier | Why |
|---|---|---|
| Player | `player_id` (database `player.id`) | Stable: ingestion never deletes or recreates player rows |
| Tournament | Clippd tournament id (e.g. `234273`) | Natural key, stable across re-ingests |
| Course | Clippd course id (e.g. `EB-USA-207`, or `legacy:230332`) | Natural key |
| School | Clippd school id (UC Davis women = `3540`) | Natural key |
| Team result | (tournament id, school id, team label) | Database ids change when a tournament is re-ingested |
| Season | Label, e.g. `2024-25` | Natural key |

## Common Query Parameters

| Parameter | Meaning | Default |
|---|---|---|
| `season` | One or more season labels (repeatable) | All seasons |
| `tournament` | One or more Clippd tournament ids | All |
| `entry_type` | `team` or `individual` player entries | Both |

## Endpoints

| Method and path | Returns (engine function → model) | Dashboard section |
|---|---|---|
| `GET /api/v1/seasons` | `queries.list_seasons` → `["2024-25", …]` | All |
| `GET /api/v1/team/results` | `team_summary` → `TeamSummary` | Team Overview |
| `GET /api/v1/team/results/{tournament_id}` | `team_tournament_result` → `TeamTournamentResult` (field at team level only) | Team Overview |
| `GET /api/v1/team/scoring` | `scoring_by_par_type` on all UC Davis rounds → `ScoringBreakdown` | Team Overview |
| `GET /api/v1/players` | `compare_players` → `PlayerComparison` | Player Profiles |
| `GET /api/v1/players/{player_id}/trend` | `player_trend` (with field averages) → `PlayerTrend` | Player Profiles |
| `GET /api/v1/players/{player_id}/scoring` | `scoring_by_par_type` on that player's rounds → `ScoringBreakdown` | Player Profiles |
| `GET /api/v1/segments?player_id=` | `segment_analysis` → `SegmentAnalysis` (team when `player_id` is omitted) | Round Analysis |
| `GET /api/v1/courses/{course_id}/holes?group_by=course\|tournament&player_id=` | `hole_stats` + `rank_holes` → `HoleStats[]`, `HoleRanking[]` | Round Analysis |
| `GET /api/v1/report` | `report.build_report` → `AnalyticsReport` (one call to bootstrap a dashboard) | All |

No endpoint returns competitor player data; none exists in the database. Individual endpoints only serve UC Davis roster players: `queries.load_player_rounds` requires a roster membership for the tournament's season.

## Response Conventions

- **Envelope:** `{"data": <model>, "meta": {"filters": {...}, "data_version": "...", "generated_at": "..."}}`.
  - `data_version` = latest `source_document.ingested_at`. It changes only when new data is ingested, so responses can be cached until then.
- **Statistics:** every statistic is an `Estimate`, `Proportion`, `PairedComparison`, `SpreadEstimate`, `Difference` or `Trend` object. Each carries its sample size (`n`, `n_clusters`), `status` (`ok`, `insufficient`, `no_data`) and `warnings`. The frontend must show sample sizes and must not plot intervals when `status` is not `ok`.
- **Formats:** rates are proportions from 0 to 1. Dates are ISO 8601. Scores to par are signed numbers.
- **Errors:**
  - `404` for an unknown player, tournament or course.
  - `422` for invalid filters.
  - `200` with `status: "no_data"` when filters are valid but select nothing.

## Example

`GET /api/v1/segments?season=2024-25` (abbreviated):

```json
{
  "data": {
    "n_rounds_used": 30,
    "excluded_rounds": {},
    "starting_holes": {"1": 15, "8": 3, "9": 6, "10": 6},
    "finish_minus_start": {
      "difference": {"mean": -0.178, "ci": {"low": -0.527, "high": 0.172, "level": 0.95},
                     "n": 30, "n_clusters": 5, "status": "ok"},
      "effect_size_dz": -0.31,
      "p_value": 0.231
    }
  },
  "meta": {"filters": {"season": ["2024-25"]}}
}
```

## Open Questions for Approval

1. **Framework:** FastAPI (new dependency) or static JSON exports.
2. **Hosting** for the API and frontend. Also, whether the dashboard needs authentication: it shows named student-athlete data.
3. **Database role:** a read-only Neon role, and how its credentials are stored.
