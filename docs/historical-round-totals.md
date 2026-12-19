# ASA Golf: Historical Round-Total Dataset (2021-22, 2022-23)

Status (2026-12-18):
- **Schema:** approved by the project manager on 2026-12-18 and implemented as migration `37671f2ff250` (seven `hist_*` tables). Applied to Neon on 2026-12-18.
- **Data:** all 17 official result PDFs are in the repository and parsed reproducibly.
  - 14 events are loaded into Neon.
  - 3 are pending review and wait for project manager decisions.
  - 3 more events have no official PDF and are excluded.
- **Hole-level data:** the hole-level tables, the analytics engine and the API are unchanged.

## Why a separate dataset

The official UC Davis result PDFs for these seasons give round totals only: no hole scores and no hole pars. The hole-level dataset has three properties these records must not break:
- `round_score` rows always have 18 `hole_score` rows;
- the analytics engine reads rounds through `hole_score`;
- competitors exist only at team level.

Separate tables make mixing impossible by construction. A "granularity" flag on `round_score` would instead need every current and future query to remember to filter on it.

## Files

| Path | Contents |
|---|---|
| `data/raw/ucdavis/results/<season>/*.pdf` | The 17 official result PDFs, unchanged |
| `data/raw/ucdavis/schedule/<season>.html` | The saved official schedule pages |
| `data/raw/ucdavis/downloads.json` | Download log: URL, HTTP status, bytes, SHA-256 and time. `saved_to` is the folder used at download time |
| `data/raw/ucdavis/recaps.json` | Heuristic classification of the 47 official recap stories (no article text) |
| `data/historical/round_totals/<season>/<slug>.json` | One parsed record per PDF (generated) |
| `data/historical/round_totals/inventory.json`, `inventory.md`, `report.md` | Generated inventory and parse report |
| `data/historical/review_decisions.json` | Review decisions (applied) and proposals (not applied) |
| `src/asa_golf/historical/` | `pdf_records.py` (parser), `schedule.py` (schedule pages), `load.py` (loader) |

```
uv run python -m asa_golf.historical.pdf_records                      # regenerate the records from the PDFs
uv run --env-file .env python -m asa_golf.historical.load --dry-run   # check and load, then roll back
uv run --env-file .env python -m asa_golf.historical.load             # load accepted records (one transaction)
```

- **Reproducible:** the parser is offline and deterministic. `tests/test_historical.py` regenerates every record, the inventory and the report, and requires byte-identical output.
- **Privacy:** the parser fails if any other school's player name (634 of them) reaches a generated file.
- **Collection:** the PDFs were downloaded on 2026-12-18 from ucdavisaggies.com and its Sidearm document CDN only, never Clippd. The prototype download script sent a browser User-Agent, so it is not in the repository. Any future collection should identify itself honestly.

## Schema (migration `37671f2ff250`)

```
hist_event          (id, slug UNIQUE, season_id FK season, name, start_date, end_date, venue_text, course_text,
                     rounds, par_per_round, par_source ('printed'|'derived'), schedule_game_ids,
                     source_document_id FK source_document, record_path, record_sha256,
                     review_status ('validated'|'reviewed'), review_note,
                     UNIQUE (season_id, name, start_date))
hist_team_result    (id, hist_event_id FK, listing_order, school_name_reported, is_uc_davis,
                     school_team_id FK school_team NULL, position, is_tied, total_strokes, total_to_par,
                     review_status ('validated'|'source_discrepancy'), review_note,
                     UNIQUE (hist_event_id, listing_order))
hist_team_round     (hist_team_result_id FK, round_number, strokes, status ('recorded'|'missing'))
hist_player_result  (id, hist_event_id, season_id, player_id, name_as_printed, identity_basis ('roster_name'|'alias'),
                     entry_type ('team'|'individual'|'unknown'), position_text, position, is_tied,
                     total_strokes, total_to_par, review_status, review_note,
                     UNIQUE (hist_event_id, player_id),
                     FK (hist_event_id, season_id) -> hist_event, FK (player_id, season_id) -> roster_membership)
hist_player_round   (hist_player_result_id FK, round_number, strokes CHECK 55-120,
                     status ('recorded'|'missing'|'withdrawn'|'disqualified'))
hist_unresolved_player_result (id, hist_event_id FK, name_as_printed, entry_type, position_text, position, is_tied,
                     total_strokes, total_to_par, hold_reason, UNIQUE (hist_event_id, name_as_printed))
hist_unresolved_player_round  (same as hist_player_round, for unresolved rows)
```

All child tables cascade on delete from their parent. A round's `strokes` is present exactly when its status is `recorded`.

### Changes from the proposal (schema review, 2026-12-18)

- **Held identities:** `hist_unresolved_player_result` and `hist_unresolved_player_round` are new. They hold UC Davis rows whose identity is held.
  - They have no player column, so player analytics cannot reach them.
  - The team results these scores count in are kept.
- **Team key:** a team row is identified by its order in the PDF's team table, not by its printed name, because one PDF prints two teams as "California".
- **Season consistency:** a composite key makes a player row's season equal to its event's season before the roster-membership key is checked.
- **Provenance:** each event stores its slug, its official schedule ids, its PDF (`source_document`: URL, repository path, SHA-256 and download time), and the path and SHA-256 of the reviewed record it was loaded from.
- **Review status:** rows carry a review status, so a value printed inconsistently in the source can be kept exactly as printed and flagged (`source_discrepancy`). An event loaded under decisions is `reviewed`, and its `review_note` lists them.
- **Names and links:**
  - `identity_basis` records whether a player matched by roster name or by alias, and `name_as_printed` keeps the source spelling.
  - `school_team_id` is set only when the printed name matches exactly one Clippd team name and appears once in the event. 59 of 204 team rows are linked, including UC Davis (Clippd 3540).

## Validation

There are two independent layers. A record is loaded only if it is validated, or if every review reason it carries has a decision in `data/historical/review_decisions.json`.

1. **Parser** (per record):
   - rounds add up to the printed total on every team row and every UC Davis row;
   - one par per round fits every row;
   - each UC Davis team round equals the best four lineup scores;
   - sections that print the same rows agree;
   - the schedule's final result agrees;
   - the rounds match the scheduled days;
   - every line of the PDF is accounted for.
2. **Loader** (re-checked, not trusted):
   - rounds per row and row sums;
   - duplicate team names and players;
   - exactly one UC Davis team;
   - each UC Davis team round equals the sum of the best four lineup scores (all of them when four played);
   - every identity agrees with the current rosters and alias registry;
   - no two records share a PDF, a slug or an event.

Loading is idempotent: rows are matched on natural keys and updated in place. On Neon, a second load left every row of every table, ids included, identical.

## Identity decisions

- **Linette Jun and Alexandra Tomita: held** (project manager, 2026-12-18).
  - They are listed for UC Davis in the official PDFs but are not on the official 2021-22 roster.
  - No canonical player was created or mapped. Their 8 results (Jun 5, Tomita 3) are in `hist_unresolved_player_result`, with the decision as `hold_reason`.
  - The team results they count in are kept.
- **"Marina Mata De La Barata" → Marina Mata: alias approved** (project manager, 2026-12-18) **and verified.**
  - The official UC Davis recaps of The Valley Invitational (2023-02-07) and The Causeway Invitational (2023-02-28) name Marina Mata, linked to roster profile 14672 (her 2022-23 roster entry).
  - The recaps give the results the PDFs print under the longer name: T66 with 245 (+29), and 80 (+8).
  - The alias is in `data/roster/aliases.json`. The loaded row keeps `name_as_printed = "Marina Mata De La Barata *"` with `identity_basis = 'alias'`.
- **Existing aliases:** "Abigail Leighton" → Abby Leighton, and "Elvira Rastvortseva" → Elle Rastvortseva.

## Event status

| Season | Event | Dates | Status | UC Davis (team) | Notes |
|---|---|---|---|---|---|
| 2021-22 | Badger Invitational | 2021-09-19 – 09-21 | Loaded, reviewed | 12th of 12, 933 | Jun and Tomita held |
| 2021-22 | The Molly Collegiate Invitational | 2021-09-27 – 09-28 | Loaded, reviewed | 14th of 14, 980 | Jun held |
| 2021-22 | Ron Moore Women's Intercollegiate | 2021-10-08 – 10-10 | Loaded, reviewed | 14th of 15, 900 | Jun and Tomita held. Par printed (BirdieFire) |
| 2021-22 | Stanford Intercollegiate | 2021-10-15 – 10-17 | Loaded, reviewed | 18th of 18, 929 | Jun held. Par 71 |
| 2021-22 | The Valley Invitational | 2022-02-07 – 02-08 | Loaded, reviewed | 10th of 12, 951 | Jun and Tomita held |
| 2021-22 | The Show | 2022-02-14 – 02-15 | **Pending review** | – | 4-player lineup; see below |
| 2021-22 | Gunrock Invitational | 2022-02-28 – 03-01 | **Pending review** | – | Another school's printed total; see below |
| 2021-22 | Juli Inkster at Meadow Club Invitational | 2022-03-07 – 03-08 | Loaded, validated | 11th of 13, 905 | |
| 2021-22 | Fresno State Classic | 2022-03-21 – 03-22 | Loaded, validated | 15th of 15, 924 | |
| 2021-22 | Big West Conference Championships | 2022-04-10 – 04-12 | Loaded, validated | T6 of 9, 952 | |
| 2022-23 | Hobble Creek Fall Classic | 2022-09-12 – 09-13 | Loaded, validated | 3rd of 18, 904 | Par 71 |
| 2022-23 | Badger Invitational | 2022-09-18 – 09-20 | Loaded, validated | T10 of 13, 904 | |
| 2022-23 | Pat Lesser Harbottle Invitational | 2022-10-03 – 10-04 | Loaded, validated | 11th of 21, 894 | Par printed (BirdieFire) |
| 2022-23 | Stanford Intercollegiate | 2022-10-21 – 10-23 | Loaded, validated | 19th of 19, 894 | Par 71 |
| 2022-23 | The Valley Invitational | 2023-02-06 – 02-07 | Loaded, validated | 2nd of 13, 898 | Validated after the Mata alias |
| 2022-23 | Lamkin Invitational | 2023-02-13 – 02-14 | Loaded, validated | 11th of 12, 949 | PDF titled "San Diego State Classic" |
| 2022-23 | The Causeway Invitational | 2023-02-27 – 02-28 | **Pending review** | – | One round; two "California" rows; see below |
| 2022-23 | University of Hawaii (Anuenue Spring Break Classic) | 2023-03-27 – 03-29 | Excluded | – | No official result PDF |
| 2022-23 | Wyoming Cowgirl Classic | 2023-04-03 – 04-04 | Excluded | – | No official result PDF |
| 2022-23 | The Big West Championships | 2023-04-16 – 04-18 | Excluded | – | No official result PDF |

The excluded events' recaps state results in prose, but no record is built from prose. They need an official result document from an allowed source.

### Pending review: decisions needed from the project manager

The loader does not apply these proposals (`proposals` in `data/historical/review_decisions.json`). Once approved, move each to `decisions` and re-run the loader.

1. **The Show (2022-02-14).** UC Davis entered four players, so the "best four of five" check cannot run. The four scores add up to the team score in every round, and the loader checks this.
   - Recommendation: accept.
2. **Gunrock Invitational (2022-02-28).** Sacramento State's printed total (866) is one more than its printed rounds (285 + 292 + 288 = 865). Its rounds equal its players' best four in every round, so the printed total is the error.
   - Recommendation: keep every value as printed and flag the row as `source_discrepancy`. UC Davis is unaffected.
3. **The Causeway Invitational (2023-02-27).**
   - The official recap says play was suspended after one round for weather. Recommendation: accept the one-round results.
   - Two teams are printed as "California". Recommendation: keep both team rows as printed (told apart by listing order) and link neither to a Clippd team.

## Loaded in Neon (2026-12-18)

| Table | Rows |
|---|---|
| hist_event | 14 (9 validated, 5 reviewed) |
| hist_team_result / hist_team_round | 204 / 612 |
| hist_player_result / hist_player_round | 65 / 195 |
| hist_unresolved_player_result / hist_unresolved_player_round | 8 / 24 |

Other effects:
- **Canonical tables:**
  - 2 seasons (2021-22, 2022-23);
  - 4 roster players who had no row yet (Naomi Danner, Andrea Gomez Lloret, Marina Mata, Elle Rastvortseva), all from the official rosters;
  - 11 roster memberships;
  - 14 source documents (the PDFs).
- **Unchanged:** every pre-existing row, checked row by row against a backup taken just before the migration.
- **Analytics:** the hole-level data and analytics are unaffected.
- **Not loaded:** the 3 pending events. Keira Wang (2022-23 roster) appears only in the pending Causeway event, so she has no row yet.

## Known source discrepancies

- **Gunrock 2022:** the Sacramento State total (above).
- **Causeway 2023:** one round, and two "California" rows (above).
- **Ron Moore 2021:** the recap gives 6,145 yards; the PDF prints 6,415. The PDF is the results document, but yardage is not stored.
- **Big West 2023:** the recap box says 12th; the schedule says 6th. There is no PDF, so nothing is recorded.

## Analytics compatibility

| Analysis | Round totals | Why |
|---|---|---|
| Scoring average (player, team round) | Yes | Needs round strokes only |
| Score relative to par | Yes, when par is printed or derived consistently | Needs one par per round |
| Round-to-round consistency (SD, mean change) | Yes | Round totals |
| Tournament performance (player per event, team finish and vs field) | Yes | Totals and team results |
| Season scoring trends | Yes | Round or event averages over time |
| Par 3/4/5 scoring | **No** | Needs hole pars and hole scores |
| Hole-by-hole statistics and rankings | **No** | Needs hole scores |
| Birdie, par, bogey and double+ rates | **No** | Needs hole scores |
| First three / final three holes (segments) | **No** | Needs hole scores and play order |

How the engine would reuse its code:
- **Team results:** team analytics (`team_summary`, `team_tournament_result`) work on `TeamResultRecord`, which has no hole data. Historical team results can use them unchanged. Schools without a Clippd id get a key such as `name:<printed name>`.
  - These are full-field team totals, so a historical "vs field" is a true team-field comparison, not the team-score proxy used for players.
- **Players:** player trends need `PlayerRoundRecord`, which carries holes. Historical player analytics would use a new `RoundTotalRecord` (no holes), and round-level functions would reuse the same statistics helpers. That keeps the hole-level functions unable to receive round totals.
- **Labelling:** any view combining seasons must label each value as hole-level or round-total-only. Charts that need holes simply have no data for 2021-23.
- **Held identities:** they never appear in player analytics. Their scores are part of the team results only.

## Not done yet

- **API:** the API does not read the `hist_*` tables yet (Sprint 4). It counts hole-level data only, so 2021-22 and 2022-23 appear with zero tournaments, and players seen only in those seasons appear with zero rounds.
- **Read-only role:** grants on the `hist_*` tables are added when the API reads them (`docs/api-security.md`).
