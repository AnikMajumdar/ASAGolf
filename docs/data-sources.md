# ASA Golf: Data Sources and Schema

Status (2026-12-24):
- **Schema:** Neon is at `c364d60a1537` (load history), applied 2026-12-21 (`docs/runbooks/database-migrations.md`).
- **Hole-level data:** 2 tournaments, 30 UC Davis rounds, 540 hole scores, 26 team results and 78 team rounds.
- **Round totals:** 17 historical events (`docs/historical-round-totals.md`).
- **2023-24, 2025-26, 2026-27:** no data; inventory, gaps and the source decisions they need in `docs/historical-seasons-2023-27.md` (Sprint 8).
- Table-by-table definitions are in `docs/data-dictionary.md`.

## Source register

Every source the project uses or has considered. "Permission" is what allows the use; official UC Davis sources are the approved fallback while Clippd is unavailable (PM decision, 2026-12-20). That fallback never licenses inferring missing statistics. A new source needs the project manager's approval before any data from it is loaded.

| Source | Owner | Data | Seasons available | Coverage in the database | Access | Permission | Reliability | Known limitations | Last verified |
|---|---|---|---|---|---|---|---|---|---|
| Official rosters (`ucdavisaggies.com/sports/womens-golf/roster`) | UC Davis Athletics | Player names per season | 2021-22 to 2026-27 (saved in `data/roster/`) | Memberships for players with loaded results | Public pages, saved as JSON with source URLs | Public official site; the identity authority (PM) | Authoritative for identity | The site's player ids change every season; printed name variants need evidenced aliases | 2026-12-18 |
| Official result PDFs (linked from the schedule and recaps) | UC Davis Athletics (results as published) | Team and individual round totals | 2021-22 (10 events), 2022-23 (7 of 10) | All 17 loaded | Public PDFs, saved byte for byte in `data/raw/ucdavis/` with a download log | Public official documents; approved (historical dataset 2026-12-18; fallback 2026-12-20) | Official; one printed discrepancy (Gunrock 2022) kept as printed | Round totals only; no par for team rounds; none for 2023-24 onward; 3 events recap-only | 2026-12-18 |
| Official schedules and recaps | UC Davis Athletics | Event list, dates, venues, narrative recaps; a results column with the team's standing after each day (and, from 2026-27, its round scores) | 2021-22 to 2026-27 (all six pages saved) | Event metadata for loaded events; the inventory of the seasons without data | Public pages (`data/raw/ucdavis/schedule/`, retrieval record in `retrieved.json`) | Public official site. Using the results column as results is **not approved** (option 4 in `docs/historical-seasons-2023-27.md`) | Official; recaps are narrative | Recaps are not result documents: no statistics are taken from them. The results column has no field scores and no players | 2026-12-24 |
| Saved Clippd tournament pages | Clippd Limited | Hole-by-hole UC Davis rounds; every team's round totals | Clippd covers 2023-24 onward; 2 events saved (2024-25) | Both saved events loaded | Saved HTML only; no further collection | **Not granted** (Terms §5, §10.3). Collection paused (PM, 2026-12-18); request pending (`docs/clippd-access.md`) | Matched the official recaps for both events, except the Royal Ka'anapali yardage (flagged) | `legacy` course ids in some 2023-24 events; one course discrepancy (231247) | 2026-12-18 |
| Clippd Partner API | Clippd Limited | Leaderboards, teams, rosters | — | Not used | Bearer key required (401 without) | **None:** no key | — | — | 2026-12-18 |
| Clippd team and schedule pages | Clippd Limited | Event inventory, current ranking | 2023-24 onward | Used only to list events, before the pause | Saved HTML | Same as Clippd above | — | Not authoritative for rosters | 2026-12-18 |
| Golfstat results (results.golfstat.com) | Golfstat | Team and individual round totals for events scored there | Linked from the official 2025-26 schedule for 1 event; Golfstat-imported events also appear in 2023-24 | None | Public pages | **Not approved:** a new source needs PM approval, after reading its terms | Unknown | Not reviewed | 2026-12-24 (identified only) |
| Host-school or conference documents (e.g. bigwest.org, the Mountain West from 2026-27) | Host schools, conferences | Possibly results for 2023-24 onward | Unknown | None | Public pages | **Not approved:** a new source needs PM approval | Unknown | Not reviewed | 2026-12-18 (identified only) |
| University of Hawaiʻi at Mānoa tournament scorecard | Host school | Royal Ka'anapali set-up (yardage) | 2024-25 | None | Not obtained | PM: the primary source for the yardage question | — | The PM does not have it (2026-12-20) | 2026-12-20 |

## Scope

- UC Davis women's golf only.
- Seasons: 2022 onward is the target.
  - Clippd covers 2023-24 onward.
  - 2021-22 and 2022-23 exist only on the official UC Davis site (see Coverage).
- Player records: UC Davis roster members only. Competitor data is kept at team/tournament level.
- Only courses the team played in the in-scope events.

## Sources

| Source | Role | Access | Status |
|---|---|---|---|
| Clippd tournament page, team view (`/tournaments/{id}/scoring/team`) | Team leaderboard (every school: round strokes, to-par, position) **and** the full player leaderboard with hole strokes, pars and yards | Saved HTML; JSON embedded in Next.js RSC payloads | Preferred raw capture. Saved for both 2025 events |
| Clippd tournament page, player view (`/scoring/player`) | Same player data; `teamLeaderboard` is null | Saved HTML | Used for the first 2025 load |
| Clippd team page (`/teams/3540`, `/roster`, `/schedule?season=2024…2027`) | Current ranking snapshot and current-season events; Clippd roster (not authoritative); schedule 2023-24 onward | Ranking and roster are in the HTML. The schedule list is rendered by browser JavaScript | Used to build the tournament inventory |
| Clippd Scoreboard Partner API (`partner.scoreboard.clippd.com`) | Search, teams, rosters, leaderboards, simple scores | Every endpoint needs a Bearer API key (401 without). Keys are issued by Clippd to integration partners | Not used; no key |
| UC Davis Athletics roster (`ucdavisaggies.com/sports/womens-golf/roster/{season}`) | Authority for player roster membership | HTML | Used for roster allowlist |
| UC Davis result PDFs (linked from `/sports/womens-golf/schedule/{season}`) | Team and individual round totals for 2021-22 and fall 2022; no hole data | PDF | Not used. If added, kept as a separate round-total-only dataset (see Historical Round Totals) |
| El Macero Classic (UC Davis-hosted) | Men's event | n/a | Excluded: men's-only. The women's event at El Macero is Battle at the Boundary (Clippd 231699) |

Terms of use:
- Clippd's `robots.txt` returns 404.
- Clippd's Terms of Service (`/information/tos`) §10.3 prohibit accessing the Service with "spiders, robots, crawlers, and data mining tools". §5 limits the licence to personal, non-commercial use.
- **Bulk or scheduled collection is paused** until Partner API access or written permission is obtained (project manager decision, 2026-12-18). No further Clippd events are ingested until then. Ingestion only parses saved files.

## Verified 2025 Data

| Clippd tournament | Dates | Course (Clippd `courseId`) | Par / yards | UC Davis rows loaded | Excluded |
|---|---|---|---|---|---|
| 234273 — 2025 Big West Women's Championship | Apr 13–15, 2025 | Spanish Trail CC – Canyon/Lakes (`EB-USA-207`) | 72 / 6,315 | Karimanal, Bai, May, Leighton, Calderon | Kuang (substitute; null strokes; sentinel totals of 100000) |
| 232994 — 2025 Dr. Donnis Thompson Invitational | Mar 24–26, 2025 | Kaanapali Golf Resort – Royal Kaanapali (`CD-USA-7081`) | 72 / 5,993 | Karimanal, Leighton, May, Bai, Calderon | None |

Validation done:
- Each round's 18 hole strokes sum to the reported round total (30 of 30 checked rounds, both events).
- Each player's three round totals sum to the reported total.
- Each UC Davis player name matches the official roster (2024–25 list).
- Each UC Davis team round equals the best 4 of its 5 lineup scores. This holds for 6 of 6 rounds here and for 97 of 97 UC Davis team rounds across all 33 completed Clippd events.

Not yet validated: hole values against an official scorecard or a second source.

## Coverage (UC Davis women)

| Season | Clippd events (completed) | Notes |
|---|---|---|
| 2021-22 | none | Official roster. 10 official result PDFs, all loaded as round totals |
| 2022-23 | none | Official roster. 7 official result PDFs (4 from the schedule, 3 from recap links), all loaded as round totals; 3 events have no official PDF |
| 2023-24 | 230332, 230467, 230844, 231012, 231699, 231177, 231247, 231314, 232366 | The first four use the `legacy` course id. 231247 has a course discrepancy (see Known Source Discrepancies) |
| 2024-25 | 233885, 234066, 232984, 233308, 233212, 233626, 232994, 233796, 234273, 236566 (NCAA Regional) | 232994 and 234273 are loaded |
| 2025-26 | 239367, 239598, 238705, 238679, 238990, 238634, 239116, 239863, 239375, 240004 | Round 3 of 239598 was cancelled |
| 2026-27 | 245327, 246452, 245216, 245218 | Six more events are scheduled for Feb–Apr 2027 |

### Coverage audit (2026-12-18)

Official UC Davis sources were checked on 2026-12-18. For each season, the official schedule page was read for result-document links. For every event without a schedule-linked document, the final official recap was read for story links.

| Season | Events (official schedule) | Hole-level data loaded | Round totals loaded | Official result PDFs | Clippd (not collected) |
|---|---|---|---|---|---|
| 2021-22 | 10 | – | 10 events | 10 | none |
| 2022-23 | 10 | – | 7 events | 7. Hawaii, Wyoming and Big West have none | none |
| 2023-24 | 10 (1 cancelled) | – | – | none on the schedule or in the final recaps | 9 events |
| 2024-25 | 10 | 2 events (232994, 234273) | – | 1: Leadership & Golf Invitational "Final Stats", which has to-par per round only (no strokes, no par, no hole scores) | 8 more events |
| 2025-26 | 10 | – | – | none. The schedule links Clippd or Golfstat live scoring | 10 events |
| 2026-27 | 10 (4 played) | – | – | none so far | 4 events |

- **Conclusion:** official UC Davis PDFs cannot fill the 2023-24 to 2025-26 gap. The only candidate gives to-par only, and strokes would need a par that it does not print, so it is not used.
- **Other routes, which need PM approval of a new source:**
  - Clippd, through the access request in `docs/clippd-access.md`;
  - documents from host schools or conferences (the Big West 2024 recap links Golfstat and bigwest.org).
- **Missing hole-level data stays missing.** No scorecard is reconstructed.

### Roster completeness (2026-12-18)

| Season | Official roster | With loaded results | Without loaded results |
|---|---|---|---|
| 2021-22 | 5 | 5 (round totals) | none. Linette Jun and Alexandra Tomita appear in the PDFs but not on the roster: held |
| 2022-23 | 7 | 7 (round totals) | none |
| 2023-24 | 8 | 0 | all 8 (no data source yet) |
| 2024-25 | 9 | 5 (hole-level) | Elina Kuang (a substitute in the loaded events), Elle Rastvortseva, Katelyn Parr, Marina Mata |
| 2025-26 | 8 | 0 | all 8 |
| 2026-27 | 7 | 0 | all 7 |

Roster memberships exist only for players with loaded results. The official roster files in `data/roster/` remain the identity authority for every season.

Every UC Davis player in these events is on that season's official roster. Name aliases (Clippd spelling → official roster name), listed in `clippd_names` in the roster files:
- "Abigail Leighton" → Abby Leighton.
- "Elvira Rastvortseva" → Elle Rastvortseva. Confirmed by the project manager on 2026-12-18 and added to the 2024-25 roster file. Both spellings use Clippd player id 21158 and resolve to one `player` row. Any future roster file for a season she played in must carry the same alias.
- `Yu "Yoyo" Bai` → Yu Bai (same Clippd player id). Clippd uses this spelling only in 2025-26 and later, which have no roster file yet.

## Known Source Discrepancies

**Event 231247 (Silicon Valley Showcase, Mar 11–12, 2024): course identity.**

| Source field | Value |
|---|---|
| Leaderboard course (`courses[]`) | Country Hills GC, Clippd course `GC-USA-6888`, par 71, 6,061 yards |
| Tournament record (`venue`, `course`) | "Green Hills Country Club", "Green Hills Course" (Millbrae, CA) |
| Same event in 2026 (Clippd 239863) | Green Hills CC, Clippd course `GC-USA-14845`, par 71, 6,081 yards, with the same 18-hole par sequence |

Decision (project manager, 2026-12-18): accept the discrepancy without changing the source course identity.
- When 231247 is ingested, its rounds keep `GC-USA-6888` / "Country Hills GC" exactly as the leaderboard reports.
- `GC-USA-6888` and `GC-USA-14845` are not merged or treated as the same course. Equivalence is unverified; it would need a scorecard or confirmation from Clippd.
- Consequence for analytics: hole-by-hole statistics group by course id, so the two Silicon Valley Showcase events are not pooled.

## Historical Round Totals (2021-22, 2022-23)

The official UC Davis result PDFs give team and individual round totals only, with no hole scores and no hole pars. Project manager decisions (2026-12-18): they form a **separate round-total-only dataset**, and the `hist_*` schema is approved.
- They are stored only in the `hist_*` tables (migration `37671f2ff250`), never in `round_score` or `hole_score`, which mean "a round with 18 hole scores" to the analytics engine.
- Hole-level analytics (par types, start/finish segments, hole-by-hole) never read them. Missing hole data is never implied or imputed.
- Round-level comparisons that span both datasets must say which dataset each number comes from.
- **Sources:** 17 official PDFs (`data/raw/ucdavis/results/`).
- **Loaded into Neon on 2026-12-18:** all 17 events with an official PDF (the last 3 after the project manager's review decisions). The 3 recap-only events are excluded. Linette Jun and Alexandra Tomita are held unresolved.
- Details, the event-by-event status and the review decisions: `docs/historical-round-totals.md`.

## Ingestion Rules

1. Keep only player rows where `schoolName == "UC Davis"` and the player is on the official roster for that season.
2. Drop players with `playerStatus == SUBSTITUTE` or missing hole strokes. Never store sentinel values (for example 100000).
3. Reject any round where the hole sum differs from the reported total.
4. Store course pars and yards per round from the tournament's `courses` payload.
5. Keep the raw payload per tournament for re-parsing, and record it in `source_document` (URL, path, SHA-256).
6. Rounds marked `CANCELLED` in `roundStatuses` (keyed by roundId) keep their course setup with `status = 'CANCELLED'`. They have no player or team scores.
7. Record each player round's `entry_type`: `team` for lineup players, `individual` for players competing alone. Also record `team_label` and `starting_hole`. Shotgun starts are common, so hole 1 is often not the first hole played.
8. Golfstat-imported events report course id `legacy` with a blank name. They get the key `legacy:{tournamentId}` and the course name from the tournament record.
9. Team results are stored for every school, at team level only. Rules:
   - The team parser never reads player fields.
   - Only complete tournaments are accepted.
   - Each round's to-par must equal strokes − counting scores × par.
   - Round strokes and to-par must sum to the totals.
   - Ties are derived from shared positions.
   - The UC Davis team score must equal the best counting scores of its lineup.

## Schema (SQLAlchemy / Postgres)

```
season            (id, label UNIQUE, start_year UNIQUE)
source_document   (id, source, url, raw_path, sha256 UNIQUE, retrieved_at NULL, ingested_at)
tournament        (id, clippd_tournament_id UNIQUE, season_id FK, name, venue, start_date, end_date,
                   is_complete NULL, team_counting_scores NULL, source_document_id FK NULL)
course            (id, clippd_course_id UNIQUE, name)
tournament_round  (tournament_id FK, round_number, course_id FK, total_par, total_yards, status ('ACTIVE'|'CANCELLED'),
                   PK(tournament_id, round_number))
hole_par_yards    (tournament_id, round_number, hole_number, par, yards, PK(all three), FK to tournament_round)
player            (id, full_name UNIQUE, clippd_player_id UNIQUE NULL)
roster_membership (player_id FK, season_id FK, source_url, PK(player_id, season_id))
round_score       (id, tournament_id FK, player_id FK, round_number, total_strokes, entry_type ('team'|'individual'),
                   team_label NULL, starting_hole NULL (1–18), UNIQUE(tournament_id, player_id, round_number))
hole_score        (round_score_id FK, hole_number, strokes, PK(round_score_id, hole_number), CHECK strokes BETWEEN 1 AND 20)
school_team       (id, clippd_school_id UNIQUE, name)              -- Clippd ids are per gender; 3540 is UC Davis women
team_result       (id, tournament_id FK, school_team_id FK, team_label, school_name_reported, position NULL, is_tied,
                   rounds_counted, total_strokes NULL, total_to_par NULL, source_document_id FK,
                   UNIQUE(tournament_id, school_team_id, team_label))
team_round_result (team_result_id, round_number, tournament_id, strokes > 0, to_par, PK(team_result_id, round_number),
                   FK(team_result_id, tournament_id) to team_result, FK(tournament_id, round_number) to tournament_round)
```

Notes:
- `season` is labelled by academic year (Aug–Jul), e.g. the Mar/Apr 2025 events are season `2024-25`.
- `player` has no team membership column. Membership is by `roster_membership`.
- Competitor schools appear only in `school_team` and `team_result`/`team_round_result`. No competitor player reaches the database.
- `clippd_player_id` links to Clippd for re-ingestion. It is stable across Clippd name variants. The roster match uses names listed in `data/roster/`. Clippd's "Abigail Leighton" maps to roster "Abby Leighton" through `clippd_names`.
- Clippd has no team hole-by-hole data. Team results are per round.
- Not stored: Clippd ranking points and the ranking snapshot (only the current one is public), and the `competingPlayers` list.

## Pydantic Models (implemented in `src/asa_golf/schemas.py`)

- `CourseRound`: 18 pars and yards per round, plus round status. Hole sums must equal the course totals.
- `PlayerRound`: 18 hole strokes (1–20 each) and the starting hole. The hole sum must equal the round total.
- `PlayerResult`: entry type and team label. Round totals must sum to the player total.
- `TeamResult` / `TeamRound` / `TeamLeaderboard`: team round strokes and to-par. Rounds must sum to the totals.
- `RosterFile` / `RosterPlayer`: roster JSON in `data/roster/`, with Clippd name aliases.

## Open Items

1. Clippd access (ToS §10.3): a Partner API key or written permission is needed before collecting the other 31 completed events. No further collection until then. The request is drafted, with its status log, in `docs/clippd-access.md`; the PM still has to send it.
2. Rosters for 2023-24, 2025-26 and 2026-27 are saved in `data/roster/` (retrieved 2026-12-18); results for those seasons need a source decision (`docs/historical-seasons-2023-27.md`).
3. 2021-22 and 2022-23 have no Clippd data. Their official result PDFs form the separate round-total dataset (see Historical Round Totals): all 17 events loaded; 3 recap-only events are excluded.
4. Scorecard cross-check for at least one 2025 event.

Resolved on 2026-12-18:
- Migration `237f7fc627f8` was applied to Neon and the two loaded events were backfilled.
- The "Elvira Rastvortseva" → Elle Rastvortseva alias is confirmed and applied.
- The 231247 course discrepancy is accepted and documented, with the source course identity retained.
