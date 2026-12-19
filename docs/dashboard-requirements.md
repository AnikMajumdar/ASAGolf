# ASA Golf: Coaching Dashboard Requirements

Status: requirements only. The frontend is not built, and no frontend framework has been chosen. Every metric below is served by the local API (`docs/api-proposal.md`); the formulas are in `docs/analytics.md`.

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
   - A banner shows the data version (`meta.data_version`) and what is loaded. Today that is 2024-25, with 2 tournaments, because Clippd collection is paused.
   - Seasons with round totals only (2021-22, 2022-23) must be shown separately and labelled. They are never mixed into hole-level charts.
7. **No causal language:** no "fatigue", "pressure" and so on. Describe what happened and how certain it is.
8. **Access:** the dashboard shows named student-athletes. It must sit behind authentication before it is shared (`docs/api-security.md`).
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
| Rounds, tournaments, scoring average, average to par, vs field (proxy) | `/players/{id}/summary` | Show warnings (rounds sharing tournaments) |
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
- the player selector lists roster players for the selected season (`/players?season=`);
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

## Later: historical round totals (2021-22, 2022-23)

The round-total dataset is approved and loaded in Neon (14 events, 2026-12-18; see `docs/historical-round-totals.md`), but the API does not expose it yet. A separate "Historical (round totals)" tab can show:
- scoring average, score to par (where the course par is known), round consistency, team finishes and season trends.

Rules for that tab:
- It must never show par-type, hole, score-type or start/finish analysis for those seasons.
- Results of held identities (Linette Jun, Alexandra Tomita) appear only inside team results, never as players.
- Until the API serves this data: 2021-22 and 2022-23 appear in `/seasons` with zero tournaments, and players seen only in those seasons have zero rounds in `/players`. The dashboard must not read that as "no data".
