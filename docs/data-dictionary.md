# ASA Golf: Data Dictionary

What every table holds, where each value comes from, and how a figure on the dashboard is computed. The models in `src/asa_golf/models.py` are the source of truth for the schema; `docs/architecture.md` (section 4) draws the relationships.

## Two datasets that never mix

| | Hole-level | Round totals ("historical") |
|---|---|---|
| Source | Saved Clippd tournament pages (`data/raw/clippd/`) | The 17 official UC Davis result PDFs (`data/raw/ucdavis/results/`) |
| Seasons | 2024-25 (two events) | 2021-22 (10 events), 2022-23 (7 events) |
| Granularity | Every hole of every UC Davis round; every team's round totals | Round totals as printed, per team and per UC Davis player |
| Tables | `tournament`, `tournament_round`, `course`, `hole_par_yards`, `round_score`, `hole_score`, `team_result`, `team_round_result` | `hist_event`, `hist_team_result`, `hist_team_round`, `hist_player_result`, `hist_player_round`, `hist_unresolved_player_*` |
| API | `/tournaments`, `/players/{id}/…`, `/team/…`, `/courses/…` | `/historical/…` |

The only place both appear together is the **team-level** timeline (`/team/timeline`), where each event is one UC Davis team result computed by the same team analytics. Hole-level analytics only ever read rounds through their `hole_score` rows, so a round-total record cannot enter them.

## Shared tables

| Table | Key columns | Meaning |
|---|---|---|
| `season` | `label` (`2024-25`), `start_year` | Seasons run August to July, labelled by the starting year |
| `player` | `full_name` (unique, canonical), `clippd_player_id` | UC Davis players only; the name is the official roster's |
| `roster_membership` | (`player_id`, `season_id`), `source_url` | The player is on that season's official roster. Every individual statistic requires it |
| `school_team` | `clippd_school_id` (unique; `3540` is UC Davis women), `name` | Schools as teams only |
| `source_document` | `source`, `url`, `raw_path`, `sha256` (unique), `retrieved_at`, `ingested_at` | Provenance: the exact file each row was loaded from. Identical files are registered once |
| `data_load` | `loader`, `status`, `started_at`, `finished_at`, `sources_total/loaded`, `changed`, `dataset_fingerprint`, `detail`, `error` | One row per loader run (below). The API serves it without `detail` and `error` |

## Hole-level tables (Clippd)

| Table | Key columns | Meaning |
|---|---|---|
| `tournament` | `clippd_tournament_id` (natural key), `season_id`, dates, `venue`, `is_complete`, `team_counting_scores` | A women's tournament UC Davis played |
| `course` | `clippd_course_id`, `name` | Only courses UC Davis actually played |
| `tournament_round` | (`tournament_id`, `round_number`), `course_id`, `total_par`, `total_yards`, `status` (`ACTIVE`/`CANCELLED`) | The round's set-up; cancelled rounds are kept and excluded from analytics |
| `hole_par_yards` | (tournament, round, `hole_number`), `par`, `yards` | Each hole's set-up as Clippd reports it |
| `round_score` | (`tournament_id`, `player_id`, `round_number`) unique; `total_strokes`, `entry_type` (`team`/`individual`), `team_label`, `starting_hole` | A UC Davis player's round. Ids are recreated by a full ingest, so nothing outside refers to them |
| `hole_score` | (`round_score_id`, `hole_number`), `strokes` (1 to 20) | Strokes on each hole |
| `team_result` | (`tournament_id`, `school_team_id`, `team_label`) unique; `position`, `is_tied`, totals, `school_name_reported` | Every school's team result, as reported (team level only) |
| `team_round_result` | (`team_result_id`, `round_number`), `strokes`, `to_par` | Each team's round totals |

## Round-total tables (official PDFs)

| Table | Key columns | Meaning |
|---|---|---|
| `hist_event` | `slug` (e.g. `2022-02-28-gunrock-invitational`), `season_id`, dates, `venue_text`, `course_text`, `rounds`, `par_per_round`, `par_source` (`printed`/`derived`), `source_document_id`, `record_path`, `record_sha256`, `review_status` (`validated`/`reviewed`), `review_note` | One event from its official PDF. `reviewed` events were loaded under the project manager's decisions in `data/historical/review_decisions.json` |
| `hist_team_result` | (`hist_event_id`, `listing_order`), `school_name_reported`, `is_uc_davis`, `school_team_id` (only when unambiguous), position, totals as printed, `review_status` (`validated`/`source_discrepancy`) | Every team row as printed; `listing_order` tells apart teams printed with the same name |
| `hist_team_round` | (`hist_team_result_id`, `round_number`), `strokes`, `status` | Printed team round totals; `status` is `recorded`, `missing`, `withdrawn` or `disqualified`, and `strokes` is null when nothing was printed |
| `hist_player_result` | `hist_event_id`, (`player_id`, `season_id`) → `roster_membership`, `name_as_printed`, `identity_basis` (`roster_name`/`alias`), `entry_type`, position, totals | A UC Davis roster player's result. The database refuses a player not on that season's roster |
| `hist_player_round` | (`hist_player_result_id`, `round_number`), `strokes`, `status` | Her round totals as printed |
| `hist_unresolved_player_result` / `_round` | `name_as_printed`, `hold_reason`, rounds | UC Davis results whose identity is **held** by PM decision (Linette Jun, Alexandra Tomita). Never a player, never in statistics; shown only in the event's `unresolved_entries` |

## Identity

- **The official roster decides who is a UC Davis player** (`data/roster/ucdavis_womens_golf_<season>.json`, from ucdavisaggies.com). A name not on that season's roster is never loaded as that season's player.
- **Aliases:** source spellings that differ from the roster are mapped only in `data/roster/aliases.json`, each with evidence (for example "Marina Mata De La Barata" → Marina Mata, verified against the official recaps). `identity_basis = alias` marks such results.
- **Held identities:** two printed names could not be matched to a roster player with evidence. They stay unresolved until the project manager decides otherwise.
- **Competitors:** no competitor player data are stored. Other schools appear only in team rows.

## Load history and the data version

- **Every run is recorded:** each loader run is a `data_load` row (`docs/runbooks/data-ingestion.md`).
- **What counts as a change:** `dataset_fingerprint` is a sha256 over the content of every data table, in UTC, independent of row order. It leaves out `source_document.ingested_at` and the recreated `round_score.id`. `changed` is true only when the fingerprint differs from the previous recorded one, so identical reloads are not changes.
- **`data_version`** (in every response's `meta`, and in `/dataset`): when the data last changed, i.e. the latest successful load that changed it. Without load history (or if the role cannot read it), the latest ingestion time.
- **Manual edits:** a change made outside a loader appears as `drift` at the next load, which records it as a change.

## Documented data-quality flags

Stored values are never changed to match another source; the discrepancy is attached to the data instead (`src/asa_golf/data_quality.py`, `docs/historical-round-totals.md`, `docs/validation-2025.md`).

| Flag | Where | Status |
|---|---|---|
| Royal Ka'anapali yardage: stored 5,993, UC Davis recap 6,013 | Tournament `232994` (2025 Dr. Donnis Thompson Invitational): `data_quality` on `/tournaments` and on the timeline | Flagged; kept as stored until the host school's official scorecard confirms the set-up |
| Gunrock 2022: Sacramento State's printed total 866; its printed rounds sum to 865 | Event `2022-02-28-gunrock-invitational`, `teams[].total_minus_rounds = 1`, `review_status: source_discrepancy` | Kept as printed (PM decision `keep_as_printed`) |
| The Show 2022: four UC Davis player scores reconcile exactly to the team scores | Event `2022-02-14-the-show` | Loaded as printed (PM decision) |
| Causeway 2023: one round (weather); two separate "California" entries | Event `2023-02-27-the-causeway-invitational`; distinguished by `listing_order`, no Clippd identity | Loaded under the PM's decision |

## What is missing

| Gap | Why |
|---|---|
| 2023-24 season | No official results document per event, and Clippd collection is paused (`docs/data-sources.md`) |
| After 2024-25 | Not collected: Clippd needs written permission or API access (`docs/clippd-access.md`) |
| Three 2022-23 events | Only recap articles exist, no official results document; excluded |
| Hole-by-hole data before 2024-25 | The official PDFs have round totals only |
| A true field scoring average per round | Not stored. The player "vs field" figure uses team totals and is labelled a proxy |

Seasons without data are reported as missing (`/dataset` coverage), never as zero.

## Where a displayed figure comes from

| Dashboard figure | API route (field) | Computed by | Read from |
|---|---|---|---|
| Team finish, field size, strokes vs field per event and season | `/team/timeline` (`events[]`, `seasons[]`, `overall`) | `analytics.team.team_summary`, `team_tournament_result` | `team_result` + `team_round_result` (hole-level events); `hist_team_result` + `hist_team_round` (round totals), via `queries.load_team_results` / `load_historical_team_results` |
| Season cards and coverage | `/seasons`, `/dataset` (`coverage`) | `queries.season_overview` | Counts over every table, by season |
| "Data last changed" | `/dataset` (`data_version`, `version_basis`) | `queries.dataset_status` | `data_load`, `source_document.ingested_at` |
| Player list: rounds and events | `/players` (`players[]`) | `queries.list_players` | `round_score`, `hist_player_round` (recorded), `roster_membership` |
| Player hole-level scoring average, to par, consistency | `/players/{id}/summary`, `/players/{id}/trends` | `analytics.player_trends.player_trend` (each complete round one observation; tournament comparisons treat tournaments as the independent units) | `round_score` + `hole_score` + `hole_par_yards`, roster players only (`queries.load_player_rounds`) |
| Player "vs field" | same (`average_strokes_vs_field`, labelled a team-score proxy) | `analytics.team.field_average_per_counting_score` | Other teams' `team_round_result` per counting score |
| Player round-total average (historical) | `/historical/players`, `/historical/players/{id}` (`summary`) | `analytics.round_totals.round_total_summary` (each event one cluster) | `hist_player_result` + `hist_player_round` (`queries.load_round_total_records`) |
| Tournament holes: difficulty, best and worst | `/tournaments/{id}/holes` | `analytics.holes.hole_stats`, `rank_holes` | `hole_score`, `hole_par_yards` |
| Scorecards | `/tournaments/{id}/scorecards` | `routes.tournament_scorecards` (play order from `starting_hole`) | `round_score`, `hole_score`, `hole_par_yards` |
| Historical event page: teams, players, held entries | `/historical/events/{id}` | `queries.get_historical_event` | `hist_*` tables, `source_document.url` |

- **Uncertainty:** every estimate carries its sample size (`n`, `n_clusters`) and a `status`. Intervals appear only when the status is `ok` (at least three independent clusters).
- **Methods:** the statistical methods are in `docs/analytics.md`.
