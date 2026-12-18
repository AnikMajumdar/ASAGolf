# ASA Golf: Historical Round-Total Dataset (2021-22, 2022-23) — Proposal

Status:
- **Proposal for review.** No migration exists and Neon is unchanged.
- The source PDFs and parsed intermediate records are in the repository for review.
- Project manager decision (2026-12-18): build this as a dataset separate from the hole-by-hole data.

## Why a separate dataset

The official UC Davis result PDFs for these seasons give round totals only: no hole scores and no hole pars. The hole-level dataset has three properties these records must not break:
- `round_score` rows always have 18 `hole_score` rows;
- the analytics engine reads rounds through `hole_score`;
- competitors exist only at team level.

## Schema proposal (not implemented)

Five new tables, all prefixed `hist_`. They reuse the canonical `season`, `player`, `roster_membership` and `source_document` tables:

```
hist_event          (id, season_id FK season, name, start_date, end_date, venue_text NULL, course_text NULL,
                     rounds_scheduled, par_per_round NULL, par_source NULL ('printed'|'derived'),
                     source_document_id FK source_document, review_status ('validated'|'needs_review'),
                     UNIQUE (season_id, name, start_date))
hist_team_result    (id, hist_event_id FK, school_name_reported, school_team_id FK school_team NULL,
                     position NULL, is_tied, total_strokes NULL, total_to_par NULL, review_status,
                     UNIQUE (hist_event_id, school_name_reported))
hist_team_round     (hist_team_result_id FK, round_number, strokes NULL, status ('recorded'|'missing'),
                     PK (hist_team_result_id, round_number))
hist_player_result  (id, hist_event_id FK, season_id, player_id, name_as_printed, position_text NULL,
                     total_strokes NULL, total_to_par NULL, entry_type ('team'|'individual'|'unknown'),
                     review_status, UNIQUE (hist_event_id, player_id),
                     FK (player_id, season_id) -> roster_membership)      -- only rostered UC Davis players
hist_player_round   (hist_player_result_id FK, round_number, strokes NULL CHECK (strokes BETWEEN 55 AND 120),
                     status ('recorded'|'missing'|'withdrawn'|'disqualified'),
                     PK (hist_player_result_id, round_number))
```

Design choices:
- **No mixing:** the hole-level tables and queries are untouched, so the engine cannot read a round total as a hole-level round. A "granularity" flag on `round_score` would need every current and future query to remember to filter on it. Separate tables make mixing impossible by construction.
- **No duplicate identities:**
  - Players come from the official season rosters through the shared alias registry (for example, PDFs print "Abigail Leighton" and "Elvira Rastvortseva").
  - The composite foreign key to `roster_membership` means only players on that season's official UC Davis roster can have records.
- **Competitors:** recorded as schools only (`hist_team_result`). There is no competitor player table.
  - `school_team_id` links a school to its Clippd team when the match is unambiguous; otherwise it stays NULL with the printed name kept.
  - Clippd ids are not invented.
- **Provenance:** every event points to its PDF in `source_document` (URL, repository path, SHA-256).
- **Recorded vs derived:**
  - Strokes, totals, to-par and positions are copied from the PDF.
  - Par is stored only when printed, or when it is derived consistently from every row (`par_source = 'derived'`).
  - Nothing is imputed: a missing round is a row with `status = 'missing'` and NULL strokes.
- **Review:** a record that fails validation is kept with `review_status = 'needs_review'` and is not loaded until a person resolves it.

## Ingestion process (proposed)

1. **Collect:** download each official result PDF linked from `ucdavisaggies.com/sports/womens-golf/schedule/{season}` (UC Davis CDN only; never Clippd). Store it unchanged under `data/raw/ucdavis/results/{season}/` and record its SHA-256.
2. **Extract:** extract text with `pypdf`. Image-only PDFs are flagged for OCR or manual entry, never guessed.
3. **Parse:** turn each PDF into an intermediate JSON record in `data/historical/round_totals/{season}/`, which is reviewable in git. Parse team lines for every school, but player lines **for UC Davis only**.
4. **Validate:**
   - each row's rounds sum to its total;
   - to-par agrees with a single par per round across rows;
   - UC Davis names resolve through the season roster and alias registry;
   - when five lineup players are identifiable, each UC Davis team round equals the best four player scores.
5. **Review:** a person resolves every `needs_review` item in a reviewed overrides file that states its justification. No automatic acceptance.
6. **Load:** only after the migration is approved. Loading is idempotent per event on natural keys and runs in one transaction. It refuses unresolved records and registers each PDF in `source_document`.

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
- **Team results:** team analytics (`team_summary`, `team_tournament_result`) work on `TeamResultRecord`, which has no hole data. Historical team results can use them unchanged; schools without a Clippd id get a key such as `name:<printed name>`.
- **Players:** player trends need `PlayerRoundRecord`, which carries holes. Historical player analytics would use a new `RoundTotalRecord` (no holes), and round-level functions would reuse the same statistics helpers. That keeps the hole-level functions unable to receive round totals.
- **Labelling:** any view combining seasons must label each value as hole-level or round-total-only. Charts that need holes simply have no data for 2021-23.

## Sources found and parsed (2026-12-18)

| Season | Events (official schedule) | Official result PDFs | Recap-only events |
|---|---|---|---|
| 2021-22 | 10 | 10 (all linked from the schedule) | 0 |
| 2022-23 | 10 | 7: the 4 fall events from the schedule, plus Valley, Lamkin (titled "San Diego State Classic") and Causeway found through official recap links | 3 (University of Hawaii event, Wyoming Cowgirl Classic, Big West 2023) |

- **Text extraction:** all 17 PDFs have extractable text (15 Golfstat, 2 BirdieFire layouts). No OCR is needed, and every PDF parsed with no unreadable lines.
- **Recaps:** 47 official recap stories were inventoried for cross-checking. No records are built from recap prose.
- **Not accessed:** links to golfstat.com and birdiefire.com live scoring were listed but not accessed.
- **Where the files are:** the parser, the 17 original PDFs (with SHA-256), the inventory and the per-event intermediate records are in the session workspace. They will move into `data/raw/ucdavis/results/` and `data/historical/round_totals/` once this approach is approved.
- **Competitor names:** an automatic check confirms that none of the 634 competitor player names in the PDFs appears in any output file.

Example parsed values (Stanford Intercollegiate, 2022-10-21 to 23; status `validated`):

| Record | Recorded (copied from the PDF) | Derived (computed) |
|---|---|---|
| UC Davis team | 19th of 19; rounds 306, 296, 292; total 894; +42 | rounds add to 894; implied team par 284 per round (4 × 71) |
| Abby Leighton (printed "Abigail Leighton", confirmed alias) | T35; 76, 72, 69; 217; +4 | implied par 71 per round, consistent with the event |
| Elle Rastvortseva (printed "Elvira Rastvortseva", confirmed alias) | T88; 82, 73, 74; 229; +16 | consistent |

## Validation results

17 records: **8 validated, 9 need review**.

- **Row sums:** rounds add to the printed total on every row except one competitor total in the Gunrock 2022 PDF. Sacramento State's rounds add to 865, but the PDF prints 866; that is an error in the source and does not affect UC Davis.
- **Best-4 check:** each UC Davis team round equals the best four UC Davis scores in all 16 events where five lineup players could be identified.
- **Par:** derived consistently from every row. It is 72 except at Stanford (both years) and Hobble Creek (71); the two BirdieFire PDFs print par 72.

## Needs review

1. **Players not on the official roster:** Linette Jun (5 events in 2021-22) and Alexandra Tomita (3 events in 2021-22) appear as UC Davis players in the official PDFs but not on the official 2021-22 roster page.
   - Rule: the roster is the authority, so they get no individual records until the program confirms their roster status.
   - Their scores still count in the official team totals.
2. **Name variant:** "Marina Mata De La Barata" (2 events in 2022-23, listed as an individual) is probably Marina Mata. The alias needs confirmation before it is added to the registry.
3. **Gunrock 2022:** one competitor's printed total disagrees with its rounds (see above). The PDF value is kept and flagged.
4. **The Show 2022:** only 4 UC Davis players, so the best-4 check cannot run. Their four scores do equal the team score each round.
5. **Causeway 2023:** only 1 round (the recap reports a weather suspension). The PDF also prints two different teams both named "California".
6. **Recap disagreements:**
   - The Big West 2023 recap box says 12th; the schedule says 6th. That event has no PDF, so nothing is recorded.
   - The Ron Moore recap gives 6,145 yards; the PDF prints 6,415. The PDF value is kept.
