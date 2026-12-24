# ASA Golf: Coaching Dashboard Requirements

Status (2026-12-20): the first dashboard is built (Sprint 5, `frontend/`): Overview, Players, Tournaments and Historical results, on the real data through the API. It runs locally only. Design: `docs/design-system.md`; architecture: `docs/architecture.md`; screenshots: `docs/screenshots/`.

Every metric below is served by the local API (contract v1.2, `docs/api-proposal.md`); the formulas are in `docs/analytics.md`. The dashboard reads data only through the API, never from database tables. The requirements below remain the reference; "Implemented (Sprint 5)" maps them to the pages.

## Implemented (Sprint 5)

| Page | Route | API |
|---|---|---|
| Overview: KPIs, team timeline (both datasets, team level, gaps for seasons without data), season cards (including missing seasons), recent results, players of each dataset, coverage and data version | `/?season=` | `/team/timeline`, `/dataset`, `/players`, `/historical/players` |
| Players: every roster player with both datasets side by side | `/players?season=` | `/players`, `/historical/players`, `/seasons` |
| Player: round totals (events, scoring average with interval, every round, events as printed with aliases) and hole-by-hole rounds (averages, to par by round, proxy labelled) | `/players/{id}` | `/players/{id}/summary`, `/players/{id}/trends`, `/historical/players/{id}` |
| Tournaments: every event of both datasets, newest first, with data and season filters | `/tournaments?data=&season=` | `/team/timeline`, `/dataset` |
| Tournament (hole by hole): data notes, finish and totals, round by round against the field, the field at team level, UC Davis players by round | `/tournaments/{id}` | `/tournaments`, `/tournaments/{id}/team-results`, `/tournaments/{id}/scorecards` |
| Historical: season comparison, events with review status and held counts, player round-total averages | `/historical?season=` | `/team/timeline?dataset=round_totals`, `/historical/events`, `/historical/players`, `/dataset` |
| Historical event: review decision, source discrepancies as printed, team rows, UC Davis players (aliases shown), held entries | `/historical/{id}` | `/historical/events/{id}` |

Not built yet: hole difficulty, segments and par-type views (`/tournaments/{id}/holes`, `/team/segments`, `/team/scoring` and the player equivalents exist in the API); sign-in (Clerk, not set up); athlete access.

## Rules for every view

1. **Sample sizes:** show them next to every number (rounds, holes, players, tournaments). Use `n` and `n_clusters` from the API.
2. **Uncertainty:**
   - Draw a 95% interval only when `status` is `ok`.
   - For `insufficient`, show the value muted with "not enough data for a range".
   - For `no_data`, show an empty state.
   - Show `warnings` in a tooltip or footnote.
3. **Score to par:** compare across courses and holes using score to par, never raw strokes. Show raw strokes only as context.
4. **Labels:** state what each number is.
   - "vs field" for players is a team-score proxy: the other schools' average counting score. The API labels it (`field_basis: "team_score_proxy"` in `/players/{id}/trends`, and a warning in `/players/{id}/summary`); show it as a proxy, never as a field scoring average.
   - The raw start-vs-finish difference includes hole difficulty. Show it with the within-hole estimate, and show "not measurable" when that has no estimate.
5. **Competitors:** they appear only as schools (team positions and team scores). There is no competitor player view.
6. **Coverage:**
   - A banner shows the data version (`meta.data_version`) and what is loaded: hole-level data for 2024-25 (2 tournaments, because Clippd collection is paused) and round totals for 2021-22 and 2022-23 (17 events).
   - Use `/seasons` (`data_granularity`) to decide which views a season can have. Seasons with round totals only (2021-22, 2022-23) are shown separately and labelled. They are never mixed into hole-level charts.
   - `data_version` changes exactly when the data changes (load history, API v1.2); `/dataset` says what it is based on and lists the seasons without data.
7. **No causal language:** no "fatigue", "pressure" and so on. Describe what happened and how certain it is.
8. **Access:** the dashboard shows named student-athletes. It must sit behind authentication before it is shared (`docs/security.md`).
   - In `oidc` mode it sends the signed-in user's access token as `Authorization: Bearer <token>`.
   - `coach` and `analyst` may see everything. Athlete (`player`) access is refused until the project manager decides how it works.
   - Handle 401 (sign in again), 403 (no access) and 503 (database or identity provider unavailable) with clear messages.
9. **Accessibility:** use colour-blind-safe palettes (score types must not rely on colour alone) and give every chart a table alternative.

## 1. Team Overview

**Purpose:** how the team is doing this season, and against whom.

| Metric | Endpoint | Notes |
|---|---|---|
| Tournaments, wins, top-three finishes | `/team/results` | Season summary |
| Per event: finish (e.g. "T11 of 17"), total, to par, strokes vs other teams' average | `/team/results` | One row per event |
| Per round: team strokes, to par, vs field, round rank | `/team/results` (`tournaments[].rounds`) | |
| Average finish percentile, team round to par, team round vs field | `/team/results` | Intervals need 3+ tournaments |
| Par 3/4/5 average to par; eagle, birdie, par, bogey and double+ rates | `/team/scoring` | Intervals clustered by player |
| Player comparison: scoring average, to par, SD; between-player share | `/players` | |
| Season list and coverage | `/seasons`, `/tournaments` | |

**Visualizations:**
- a results table (date, event, finish, field size, score, to par, vs field), with rows linking to Tournament Analysis;
- diverging bars of strokes vs field per event;
- a finish-percentile dot plot over time;
- par-type cards with an interval bar (only when `ok`);
- stacked score-type bars per par type;
- a player comparison table with a small round-score sparkline.

**Filters:**
- season (multi-select);
- entry type (lineup only vs all UC Davis rounds);
- clicking an event opens its tournament page.

**Limitations:**
- 2024-25 has only 2 events, so cross-tournament averages have no interval.
- Field comparisons are team-level only.
- Rankings and points from Clippd are not stored.

## 2. Individual Player Profiles

**Purpose:** one player's scoring, how it has changed, and where strokes go.

| Metric | Endpoint | Notes |
|---|---|---|
| Rounds, tournaments, scoring average, average to par, vs field (proxy) | `/players/{id}/summary` | Show warnings (rounds sharing tournaments). `historical_events` and `historical_rounds` say whether a Historical tab applies |
| Consistency: SD of round to par (with interval), mean change between rounds, best and worst round | `/players/{id}/summary` | |
| Rounds in date order: strokes, to par, field average, vs field | `/players/{id}/trends` (`rounds`) | |
| Per tournament: average to par, vs own average, vs other rounds (Welch difference) | `/players/{id}/trends` (`tournaments`) | |
| Trend in to par per tournament | `/players/{id}/trends` (`to_par_trend`) | Needs 3+ tournaments |
| Par 3/4/5 scoring and score-type rates | `/players/{id}/scoring` | Clustered by round |
| Start vs finish for the player | `/team/segments?player_id=` | Often "not measurable" |
| Best and worst holes on a course | `/courses/{course_id}/holes?player_id=` | Minimum scores per hole |

**Visualizations:**
- KPI cards that always show n;
- a line or point chart of round to par over time, coloured by tournament, with the field proxy as a reference line;
- tournament comparison bars with intervals when `ok`;
- par-type grouped bars against the team average from `/team/scoring`;
- a score-type distribution bar;
- consistency shown as a range band.

**Filters:**
- the player selector lists roster players for the selected season (`/players?season=`). `rounds` counts hole-level rounds and `historical_rounds` counts round totals, so a 2021-22 player is not shown as having no data;
- season and tournament filters.

**Limitations:**
- Few rounds per player (6 in 2024-25).
- Rounds in one tournament share conditions, so intervals may be optimistic.
- The trend needs at least 3 tournaments.
- "vs field" is a proxy.
- Only UC Davis roster players have profiles.

## 3. Tournament and Round Analysis

**Purpose:** what happened in one event and its rounds, hole by hole.

| Metric | Endpoint | Notes |
|---|---|---|
| Event set-up: dates, venue, course, par and yardage per round, cancelled rounds | `/tournaments` | Flag a cancelled round |
| UC Davis finish and the field at team level, with round-by-round strokes | `/tournaments/{id}/team-results` | Schools only |
| Scorecards: each UC Davis round hole by hole, with starting hole and play order | `/tournaments/{id}/scorecards` | Mark shotgun starts |
| Hole difficulty for UC Davis: average to par, SD, score-type rates, vs same-par holes, best and worst | `/tournaments/{id}/holes` | Minimum scores per hole (`min_scores`) |
| First three, middle twelve and final three holes played; raw and within-hole comparisons | `/tournaments/{id}/segments` | Show "not measurable" when the within-hole estimate is unavailable |

**Visualizations:**
- a team leaderboard table, highlighting UC Davis;
- round-by-round lines of team strokes vs the field average;
- a scorecard grid (holes × players, colour plus symbol by score type) with a marker on each player's first hole;
- a hole difficulty bar chart (average to par by hole, grouped by par) with n;
- a segment panel showing the raw difference next to the within-hole estimate, with the explanatory note.

**Filters:**
- tournament, round, player and entry type;
- minimum scores for rankings;
- a toggle between hole-number order and play order on scorecards.

**Limitations:**
- There is no field hole-by-hole data, so a hard hole for everyone looks like a weak UC Davis hole.
- When every round starts on hole 1 (the 2025 Big West), start vs finish cannot be separated from hole difficulty.
- Event 231247's course is stored as Clippd reports it ("Country Hills GC"); see `docs/data-sources.md`.
- A cancelled round has no scores.

## 4. Historical (round totals): 2021-22 and 2022-23

**Purpose:** the team's and players' results in the seasons before hole-level data exists, from the official UC Davis result PDFs (17 events; `docs/historical-round-totals.md`).

| Metric | Endpoint | Notes |
|---|---|---|
| Events per season with dates, venue, course, rounds, par and its source, and the UC Davis finish and round strokes | `/historical/events?season=` | `review_status` and `review_note` explain events loaded under review decisions |
| One event: every school's team row (position, rounds, total, to par), UC Davis player results, held entries | `/historical/events/{event_id}` | Team level only for other schools |
| Source discrepancies | `/historical/events/{event_id}` (`teams[].review_status`, `total_minus_rounds`) | E.g. Gunrock 2022: Sacramento State's printed 866 vs rounds that add to 865. Show both values; never correct them |
| A player's events, rounds, totals and to par | `/historical/players/{id}?season=` (`events`) | `name_as_printed` shows the source spelling (e.g. "Marina Mata De La Barata") |
| A player's round-total scoring average and average to par | `/historical/players/{id}` (`summary`) | Each event is one cluster: no interval below 3 events |
| Season coverage | `/seasons` | `historical_events`, `historical_player_rounds` |

**Visualizations:**
- a season results table (date, event, finish, field size, team total, to par);
- one event's team leaderboard, highlighting UC Davis, with a visible flag on discrepant rows;
- a player's round totals over time (strokes, or to par where known), with event markers;
- scoring-average cards that always show n and the number of events.

**Rules:**
- **No hole-level views:** never show par-type, hole, score-type or start/finish analysis for these seasons. The data does not exist.
- **Separate datasets:** never combine round totals with hole-level rounds in one average, chart or trend without labelling which dataset each value comes from.
- **Held identities:** results of held identities (Linette Jun, Alexandra Tomita) appear only in an event's `unresolved_entries`, labelled "identity unresolved". Never list them as players or include them in player statistics. Their scores are part of the UC Davis team result.
- **Missing values:** a value the PDF does not print is shown as missing, never filled in. For example, there are no team totals for the single-round Causeway 2023.
- **Clippd links:** the two "California" rows at Causeway 2023 are separate entries, and neither links to a Clippd team.

**Limitations:**
- Round totals only.
- Par is derived from printed scores to par in most events; `par_source` says which.
- Three 2022-23 events have no official PDF and are not shown.
- Analytics across historical team results (such as the average finish) are not served yet; show per-event data.

## Remaining gaps (2026-12-20)

- **Backend readiness:** the project manager approved the Sprint 4 checkpoint on 2026-12-20. Before building, confirm the frontend stack, the metrics and filters, missing-data handling, user roles and hosting.
- **Sign-in:** Clerk (project manager, 2026-12-20). The dashboard gets a token from the `asa-golf-api` JWT template and sends it as a bearer token (`docs/security.md`). The Clerk application is not set up yet.
- **Data coverage:** 2023-24, 2025-26, 2026-27 and most of 2024-25 have no data until Clippd grants access or the project manager approves another official source (`docs/historical-seasons-2023-27.md`).
- **Athlete access:** the `player` role is refused; the PM must decide how athletes see their own data.
- **Historical team analytics:** no summary statistics across events yet.
- **Data version:** no load-history table, so `data_version` misses re-loads of existing documents.
- **Hosting and deployment:** not decided (`docs/deployment.md`).
