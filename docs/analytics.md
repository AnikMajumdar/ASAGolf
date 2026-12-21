# ASA Golf: Analytics Engine

The analytics engine turns stored rounds and team results into performance metrics for UC Davis women's golf. It covers five areas:
- scoring by par type
- the first and last holes played
- hole by hole
- player trends
- team results against the field

This document defines every metric, the statistical methods and their assumptions, the data the engine needs, its known limitations, and how to run it.

## Scope and Rules

- **Players:** individual analytics cover only UC Davis women's players who are on the official roster for the season of the tournament.
- **Competitors:** competitors appear only at school/tournament level (team position, team strokes and to-par per round). The engine has no competitor player records.
- **Hole-level data only:** analytics use rounds with hole-by-hole scores. Round-total-only records (such as the 2021-22 and 2022-23 result PDFs, if they are ever loaded) are a separate dataset and never enter these calculations.
- **Descriptive only:** results describe what happened. They are not explanations. Fatigue, morale, nutrition and similar causes are hypotheses that this data cannot test.

## Architecture

```
database ──► asa_golf.queries ──► analytics records ──► asa_golf.analytics.* ──► result models ──► report / future API
             (SQLAlchemy, the only DB access)          (pure calculations)       (Pydantic, JSON-ready)
```

| Module | Role |
|---|---|
| `analytics/records.py` | Input records: `HoleResult`, `PlayerRoundRecord`, `TeamResultRecord`. Score types, play order, cluster choice, filters |
| `analytics/statistics.py` | Distributions (Student t, chi-square), cluster-robust means, proportions, paired comparisons, spreads, ICC, Welch differences, trends. Standard library only |
| `analytics/scoring.py` | Scoring by par type |
| `analytics/segments.py` | First three, middle twelve and final three holes played |
| `analytics/holes.py` | Hole-by-hole statistics and rankings |
| `analytics/player_trends.py` | Player trends, tournament comparisons, consistency, player comparison |
| `analytics/team.py` | UC Davis team results, the field, and cross-tournament summary |
| `analytics/round_totals.py` | Historical round totals (2021-22, 2022-23): `RoundTotalRecord` (no holes) and a player's round-total summary |
| `queries.py` | Loads analytics records from the database (outside the analytics package) |
| `report.py` | Command line report (text or JSON) |

The analytics package imports no database or web code. A test enforces this. Every function takes records and returns frozen Pydantic models, which serialize with `model_dump(mode="json")`.

## Data Requirements

| Analysis | Needs | Rounds left out |
|---|---|---|
| Par-type scoring | Hole strokes and hole pars | None. Every recorded hole counts, including holes from incomplete rounds |
| Start and finish segments | All 18 hole scores and the round's starting hole | Incomplete rounds; rounds with no starting hole (counted by reason) |
| Hole by hole | Hole strokes, pars and course id; yardage optional | None |
| Player trends | Complete rounds; tournament dates; field averages are optional | Incomplete rounds (counted) |
| Team results | `team_result` and `team_round_result` rows for every school in the tournament | Teams with a different number of rounds are left out of total-score comparisons |

`asa_golf.queries.load_player_rounds` enforces these rules at the source:
- Rounds are read through their `hole_score` rows joined to `hole_par_yards`, so a round with no hole scores is never loaded.
- The player must have a `roster_membership` row for the tournament's season.
- Rounds in a `CANCELLED` tournament round are not loaded.

## Metric Definitions

Notation: for a hole score, `s` is strokes, `p` is par and `d = s − p` is the score to par. `n` is the number of observations.

### Score types

| Type | Rule |
|---|---|
| eagle or better | d ≤ −2 |
| birdie | d = −1 |
| par | d = 0 |
| bogey | d = +1 |
| double bogey or worse | d ≥ +2 |

The five types cover every score, so their rates add up to 1. "Birdie or better" is eagle-or-better plus birdie. Rates are reported as proportions from 0 to 1; percentage = 100 × rate.

### Scoring by par type (`scoring.scoring_by_par_type`)

The following metrics are given for par 3, par 4 and par 5 (plus any other par present), and for all holes:
- **Average strokes** = Σs / n.
- **Average score to par** = Σd / n.
- **Rate of each score type** = count / n.
- **Sample sizes:** holes (`n_holes`), rounds and players.

A par with no holes is still reported, with n = 0, status `no_data` and empty values. The same function serves one player (pass that player's rounds) or the team (pass every UC Davis round). Use `filter_rounds(..., entry_types=["team"])` to limit it to lineup rounds.

### Start and finish segments (`segments.segment_analysis`)

- **Play order:** a round that starts on hole `h` is played in this order: h, h+1, …, 18, 1, …, h−1. Position i (1–18) is hole ((h − 1 + i − 1) mod 18) + 1.
  - Example: a shotgun start on hole 10 plays holes 10–12 first and holes 7–9 last.
- **Unknown order:** when the starting hole is unknown, the round is left out. Hole 1 is never assumed.
- **Segments:** positions 1–3 (first three), 4–15 (middle twelve) and 16–18 (final three).

For each usable round r and segment g:
- `to_par(r, g)` = mean of d over the segment's holes.
- `strokes(r, g)` = mean of s over the segment's holes.
- `par(r, g)` = mean of p over the segment's holes.

What is reported:
- **Segment average to par per hole** = mean over rounds of `to_par(r, g)`. Average strokes per hole and average par per hole are reported as context. The par mix of a segment depends on where the round started, so segments are compared using score to par, not raw strokes.
- **Paired comparisons** within each round, in score to par per hole:
  - final three − first three ("finish minus start");
  - first three − middle twelve;
  - final three − middle twelve.

  A positive value means the later segment was played worse.

  These raw comparisons also contain the difference in difficulty between the holes involved. When every round starts on hole 1, "first three" always means holes 1–3 and "final three" always means holes 16–18.
- **Within-hole finish vs start** (`finish_minus_start_within_hole`): the same hole played among the final three compared with the same hole played among the first three, after removing hole effects (per tournament, course, hole and par) and player effects. Also reported:
  - `holes_played_first_and_last`: the number of holes played in both positions;
  - `scores_on_those_holes`: the scores on those holes, which carry this comparison.

  If no hole was played in both positions, this comparison cannot be made and no estimate is given.

### Hole by hole (`holes.hole_stats`, `holes.rank_holes`)

Holes are grouped by course id, hole number and par. With `group_by="tournament"`, they are also grouped by tournament. The same hole number on different courses, or a hole whose par changed between set-ups, is never pooled. For each hole:
- Average strokes; average to par (Σd / n).
- Consistency = sample SD of d on that hole.
- Score-type rates.
- Yardage range.
- **vs par-type average** = the hole's average to par minus the average to par of all holes with the same par in the same group (course, or course and tournament).

Ranking: within each group, holes with at least `min_scores` scores (default 5) are ordered by average to par, lowest first. Ties are broken by vs par-type average, then hole number. Best = the first `count`; worst = the last `count`, with no hole in both lists. Holes below the minimum are listed as `not_ranked`.

### Player trends (`player_trends.player_trend`, `player_trends.compare_players`)

These metrics use complete rounds only. Round strokes = Σs; round to par = Σd.

- **Rounds:** every round, in date order (tournament start date, then round number).
- **Scoring average** = mean round strokes; **average to par** = mean round to par.
- **Per tournament:**
  - scoring average, average to par and total to par;
  - **vs player average** = tournament average to par minus the player's overall average to par;
  - **vs other rounds** = Welch difference between this tournament's rounds and all of the player's other rounds (score to par).
- **Consistency:**
  - SD of round to par, with a chi-square interval;
  - **mean absolute change** = mean of |to_par(i) − to_par(i−1)| over consecutive rounds in date order;
  - best and worst round.
- **Trend** = least-squares slope of each tournament's average to par against tournament order (0, 1, 2, …). Units: strokes to par per round, per tournament played. It needs at least 3 tournaments.
- **Field-adjusted score** (optional): round strokes minus the other schools' average counting score for that round (see Team results; UC Davis is excluded from its own baseline). This is a team-level proxy for how hard the round played.
- **Warnings:** when a player's rounds come from fewer tournaments than rounds, the result warns that intervals treating rounds as independent may be too narrow.
- **Season filter:** `seasons=[...]` limits every metric to those seasons.
- **Player comparison:** each player's scoring average, average to par and SD. The **between-player share** is the ICC of round to par, grouped by player.

### Team results (`team.team_tournament_result`, `team.team_summary`)

The team is UC Davis (Clippd school id 3540), using the A team if the school entered more than one. Each metric covers one tournament:

| Metric | Formula |
|---|---|
| Field size | Number of team entries in the tournament |
| Finish label | Position, with "T" when another team shares it |
| Finish percentile | (field size − position) / (field size − 1); 1 = won, 0 = last |
| Teams beaten | Teams with a worse (higher) position |
| Strokes behind winner | Team total − lowest total among teams with the same number of rounds |
| Field average total | Mean total of the *other* teams with the same number of rounds |
| Strokes vs field (total) | Team total − field average total |
| Round strokes vs field | Team round strokes − mean strokes of the other teams that have a score for that round |
| Round rank | 1 + number of teams with fewer strokes in that round |
| Field average per counting score | For each round: the mean, over teams, of team strokes ÷ counting scores (usually 4). The report and API leave UC Davis out when comparing UC Davis players |

Across tournaments:
- wins and top-three finishes;
- average finish percentile;
- average team round to par;
- average team round vs the field.

Each tournament is one independent unit.

**Team timeline across both datasets** (`/api/v1/team/timeline`, Sprint 5). The historical team rows (official PDFs, 2021-22 and 2022-23) are converted to the same team records (`queries.load_historical_team_results`) and go through the same functions as the Clippd team results. This is valid because both datasets hold the same team-level facts: positions, team round totals and totals for every team.
- **Team round to par:** unknown for historical events, because the PDFs do not print how many scores count. It is `None`, so averages to par use hole-level events only.
- **Printed values:** used exactly as printed. Gunrock 2022's Sacramento State total (866, rounds sum 865) is kept, and the event carries a `data_quality` note.
- **Schools:** those not linked to a Clippd id are identified by their row in the PDF. UC Davis is identified by the PDF's own UC Davis flag.
- **Not a player measure:** strokes vs field compares team totals with the other teams' totals. It is not a player-versus-field measure, and the API's `methodology` says so.

### Historical round totals (`round_totals.round_total_summary`)

The 2021-22 and 2022-23 official results give round totals only. `RoundTotalRecord` has no holes, so the hole-level functions above can never receive one. The API serves these under `/historical` (`docs/api-proposal.md`).

- **Records:** only recorded rounds of players on that season's official roster. Results whose identity is held are never read.
- **Scoring average:** strokes per round.
- **Average to par:** strokes minus the event's par per round, which is printed in the PDF or derived consistently from every row's score to par. Rounds from an event without a usable par are left out, with a warning.
- **Independence:** a player's rounds in one event share the course and conditions, so each event is one cluster (CR1, t on k − 1 df). An interval needs at least 3 events.
- **Not available:** par-type, score-type, hole and segment statistics, because these rounds have no hole data.

## Statistical Methodology

### Descriptive and inferential results

- **Descriptive** results summarize the observed data: means, rates, SDs, positions and differences.
- **Inferential** results add uncertainty, as 95% intervals (and p-values for paired comparisons). Their purpose is to show how far a number might move with a different sample of rounds.

Every estimate returns:
- its sample size `n`;
- its number of independent clusters `n_clusters`;
- a `status`: `ok`, `insufficient` (descriptive only, too little data for an interval) or `no_data`;
- `warnings`.

### Repeated observations

Scores are not independent:
- holes are nested in rounds, and rounds are nested in players;
- players in the same round share the course and conditions;
- rounds in a tournament share the course.

Treating every hole as an independent observation would understate uncertainty, so intervals are cluster-robust. Observations within a cluster may be correlated in any way. Only the clusters are assumed independent.

| Analysis | Cluster (independent unit) |
|---|---|
| Team-level par types, segments, holes (several players) | Player |
| One player's par types or holes | Round |
| One player's round averages and tournament comparisons | Round (each round is one value) |
| Team results across tournaments | Tournament |

Mean (`clustered_mean`): ȳ = Σy / n. The standard error is the CR1 cluster-robust estimator:

    Var(ȳ) = k / (k − 1) · Σ_c (Σ_{i∈c} (y_i − ȳ))² / n²

where k is the number of clusters. The 95% interval is ȳ ± t(0.975, k − 1) · SE.
- When every cluster holds one value, this equals the usual s / √n.
- With fewer than 3 clusters there is no interval (`insufficient`). With 2 clusters a t interval has 1 degree of freedom (t = 12.7), so it is too unstable to show.
- With fewer than 5 clusters the interval is flagged as approximate and wide.
- Bounded quantities, such as the finish percentile, have their interval clipped to the possible range, with a warning.

Rates (`clustered_proportion`):
- **Design effect** = cluster-robust variance ÷ p(1 − p)/n, never below 1.
- **Interval:** a Wilson interval computed on the effective sample size n / design effect.
- At a rate of 0 or 1 the design effect cannot be estimated. The interval then assumes independence, and a warning is added.

### Start versus finish

- **Paired design:** each round supplies its own first-three, middle-twelve and final-three values. Segments are compared within the same round, so player and day effects cancel out.
- **Test:** the per-round differences are analysed with the clustered mean, using players as clusters. The test is a t test on k − 1 degrees of freedom.
- **Effect size:** dz = mean difference ÷ SD of the differences.
- **Sensitivity check:** `cluster_means` gives each player one value (their mean difference), so players with more rounds do not dominate.
- **Precision:** with 5 players the test has 4 degrees of freedom. Only large, consistent differences would be detected. A non-significant result is not evidence that start and finish are the same.
- **Hole difficulty:** the paired design removes player and day effects but **not** hole difficulty. The raw comparison is therefore descriptive. The within-hole estimate removes hole and player effects as fixed effects, using alternating projections (Frisch–Waugh–Lovell), and gives a CR1 interval clustered by player with the small-sample factor (n − 1)/(n − p).
  - Only holes played both early and late (from varied or shotgun starts) identify it.
  - In the 2024-25 data only holes 8 and 9 at the Thompson Invitational qualify (30 scores). The estimate is −0.75 strokes per hole, with a 95% CI from −1.61 to +0.11, so the data cannot answer the question yet.

### Comparing tournaments

- **Within one player:** a tournament's rounds are compared with the player's other rounds using a Welch difference in means (unequal variances, Welch–Satterthwaite df). Rounds in one tournament share course and conditions, so the tournaments are the independent units: an interval is given only when the player's rounds come from at least 3 tournaments and each group has at least 3 rounds. Otherwise the difference is reported without an interval (`insufficient`). With 2–3 rounds per tournament, the intervals that are given are wide.
- **Score to par:** this adjusts for course par but not for course difficulty or weather.
- **Field-adjusted score:** a team-level proxy for difficulty, based on the other schools only. It is lower than a true field average because only each team's best scores count. Outputs label it: `PlayerTrend.field_basis` is `team_score_proxy`, and a warning says it is not a true field scoring average. A true field scoring average per round would be a tournament-level aggregate (no player records). Storing it needs a schema change, which is proposed but not approved.

### Consistency

- **Round-to-round:** the SD of round to par, with a chi-square interval [√(df·s²/χ²₀.₉₇₅), √(df·s²/χ²₀.₀₂₅)], where df = n − 1. It needs at least 3 rounds; with 2, the SD is reported without an interval (`insufficient`). This assumes roughly normal, independent rounds. Rounds in the same tournament share a course, so the interval is optimistic.
- **Between players:** the between-player share (ICC(1), one-way ANOVA estimator, floored at 0) is the share of round-score variance due to differences between players rather than within a player.

### Mixed-effects models (planned, not used yet)

A model such as `to_par ~ segment + (1 | player) + (1 | tournament_round)` would estimate the overlapping player and round effects together. It is not used in this version, for three reasons:
- With 5 players and 6 tournament rounds, the variance components cannot be estimated reliably.
- It would need a new dependency (for example statsmodels).
- The cluster-robust intervals above are valid under the same dependence, and simpler to check.

Revisit it once several seasons are loaded (roughly 10 or more players and 20 or more tournament rounds).

### Multiple comparisons and interpretation

- **Many comparisons:** hole rankings and player tables involve many comparisons at once. Treat them as descriptive. Do not read individual p-values for each hole as discoveries.
- **No causal claims:** a difference between the first and final holes does not explain why it happened.

## Known Limitations

- **Sample size:** the hole-level dataset is 2 tournaments, 5 players and 30 rounds, with one course per tournament. Most intervals are wide. Cross-tournament comparisons (team results across events, a tournament against a player's other rounds) have only 2 tournaments, so they are reported without intervals: an interval needs at least 3 independent clusters.
- **Hole difficulty:** there is no field hole-by-hole data. Hole rankings are relative to par, so a hole that is hard for everyone looks like a weak UC Davis hole. Competitor player data is deliberately not stored, and Clippd's hole statistics pages cannot be collected.
- **Crossed effects:** clustering by player does not capture correlation between players in the same round from shared conditions. Mixed models with crossed effects are the planned remedy.
- **Starting hole:** Clippd's starting hole is taken as correct. Holes are assumed to be played in ascending order from the start, wrapping from 18 to 1.
- **Course identity:** courses are identified as Clippd reports them. Event 231247's course discrepancy is kept as reported (see data-sources.md), and 2023-24 golfstat events use per-tournament `legacy:` course keys. Holes on differently keyed courses are never pooled.
- **Identifiers:** team results are updated in place on their natural key (tournament, school, team label), so their ids are stable on re-ingest. The API still uses the natural key.
- **Coverage gap:** 2021-22 and 2022-23 have no hole-level data and are not part of any hole-level analysis. Their round totals are in the separate `hist_*` tables (`docs/historical-round-totals.md`). Only `round_totals.round_total_summary` uses them, and it never combines them with hole-level rounds.
- **Use of results:** no coaching conclusions are drawn from the current dataset (project manager direction, 2026-12-18). Reassess the analytics only when meaningfully more data is loaded, for example the 2023-24 to 2025-26 events if Clippd grants access.

## Running the Analytics Locally

```
uv sync --python 3.12
uv run pytest -q                                   # analytics unit tests use labelled synthetic data only
uv run --env-file .env python -m asa_golf.report --season 2024-25
uv run --env-file .env python -m asa_golf.report --season 2024-25 --player "Vani Karimanal" --format json --output report.json
```

- `--env-file .env` loads `DATABASE_URL` without shell parsing; the value contains `&`, so `source .env` fails.
- On PostgreSQL the report runs in a read-only transaction.

From Python:

```python
from sqlalchemy.orm import Session
from asa_golf.ingest import make_engine
from asa_golf.queries import load_player_rounds, load_team_results
from asa_golf.analytics import scoring_by_par_type, segment_analysis, team_summary

with Session(make_engine()) as session:
    rounds = load_player_rounds(session, seasons=["2024-25"])
    teams = load_team_results(session, seasons=["2024-25"])
print(scoring_by_par_type(rounds).for_par(5).average_to_par)
print(segment_analysis(rounds).finish_minus_start.difference)
print(team_summary(teams).tournaments[0].finish_label)
```

## Example: 2024-25 (Neon data as of 2026-12-18)

- **Team:** T11 of 17 at the Dr. Donnis Thompson Invitational (880, +16; 4.9 strokes worse than the other teams' average). 2nd of 9 at the Big West Championship (881, +17; 18.6 strokes better than the other teams' average).
- **Par types (540 holes, 5 players):** average to par +0.158 on par 3s, +0.143 on par 4s and +0.008 on par 5s. Birdie rates are 9.2%, 15.3% and 24.2%.
- **Start versus finish (30 rounds; 15 started on hole 1 and 15 on hole 8, 9 or 10):** the raw comparison shows the final three holes played 0.18 strokes per hole better than the first three (95% CI −0.53 to +0.17). That figure is mostly about which holes were involved: at the Big West it is entirely hole difficulty, holes 16–18 against holes 1–3. Comparing the same holes (only holes 8 and 9 qualify) gives −0.75, with a 95% CI from −1.61 to +0.11. There is no reliable evidence of a start or finish effect.
- **Players:** scoring averages range from 71.83 to 76.33. About 20% of round-score variance lies between players (ICC 0.20).
