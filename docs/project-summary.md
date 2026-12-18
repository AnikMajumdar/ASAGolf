# ASA Golf: Project Summary

## Purpose
ASA Golf is a performance analytics platform for the UC Davis Women's Golf team. The current phase covers only data collection, database design, and ingestion.

## Rules
- UC Davis women's players only. Women's events only.
- Only courses the team played.
- No fabricated data.
- Competitor data is kept at team/tournament level. No competitor player rows are stored.
- Seasons from 2022 onward. Currently only two 2025 events are loaded. Clippd covers 2023-24 onward (see Open Items).
- Clippd is the only given data source. Automated collection was approved before the ToS were reviewed; it is now paused, because ToS §10.3 prohibits crawlers. Ingestion parses saved files only.
- The official UC Davis site is the roster authority.

## Approved Stack
Python 3.12, Pydantic, SQLAlchemy 2.x, Alembic, Neon PostgreSQL. Pandas was listed but is not used yet. Tooling: `uv` (system Python is 3.9, too old).

## Repository
- Remote: https://github.com/AnikMajumdar/ASAGolf (branch `main`)
- First commit: `40667ca`, "Add Clippd ingestion pipeline for 2025 UC Davis women's events"
- `.env` holds `DATABASE_URL` (Neon). It is git-ignored and must never be committed or printed.
- `.env.example` documents the variable. Use scheme `postgresql+psycopg://` (the plain `postgresql://` scheme would pick psycopg2, which is not installed).

### Layout
- `src/asa_golf/clippd.py`: parses saved Clippd tournament pages, which embed their data as Next.js RSC payloads (`self.__next_f.push`).
  - `read_board` returns the payload. `parse_tournament`/`load_tournament` return the UC Davis player data.
  - It excludes substitutes, missing strokes and sentinel to-par values (e.g. 100000). It skips `CANCELLED` rounds.
  - It records entry type, team label and starting hole, and keys `legacy` courses per tournament.
  - `parse_team_results` returns the team leaderboard for every school, reading team-level fields only.
- `src/asa_golf/schemas.py`: Pydantic models.
  - `CourseRound`, `PlayerRound`, `PlayerResult`, `ExcludedEntry`, `TournamentData`.
  - `TeamRound`, `TeamResult`, `TeamLeaderboard`.
  - `RosterPlayer`, `RosterFile`.
  - Checks: 18 holes, pars/yards sums, strokes 1–20, round totals, team totals.
- `src/asa_golf/models.py`: SQLAlchemy 2.0 models (source of truth for the schema).
- `src/asa_golf/ingest.py`:
  - `season_for`, `load_roster`, `match_roster`, `register_source`.
  - `ingest_tournament`: idempotent per tournament. It deletes and reinserts scores and hole pars, and updates rounds in place so team rows survive.
  - `check_team_scores` (UC Davis team round = best counting lineup scores), `ingest_team_results` (idempotent), `backfill_round_details` (non-destructive).
  - CLI `main`, with a `--backfill` mode.
- `alembic/` and `alembic.ini`: migrations. `alembic/env.py` reads `DATABASE_URL`.
  - Initial migration: `alembic/versions/8007b6d10455_initial_schema.py` (applied to Neon).
  - Team results: `alembic/versions/237f7fc627f8_team_results_and_round_details.py` (additive; **not yet applied to Neon**).
- `data/roster/ucdavis_womens_golf_2024-25.json`: roster allowlist (9 players). Clippd "Abigail Leighton" is aliased to roster "Abby Leighton" via `clippd_names`.
- `data/raw/clippd/`: raw HTML for the two 2025 events. Files: `*_player.html` (first load) and `*_team.html` (team view, which also has team results).
- `docs/data-sources.md`: sources, coverage, rules and schema.
- `tests/test_clippd_ingest.py`: 12 tests.
  - Original: substitutes, the Thompson load, the hole-sum check, idempotent ingest, and men's/out-of-season rejection.
  - New: team leaderboard and ties, idempotent team ingest with no competitor players, cancelled rounds, the best-N check, individual entries, legacy course keys, and the non-destructive backfill.

## Schema (Postgres)
Applied on Neon (`8007b6d10455`):
- `season(id, label UNIQUE, start_year UNIQUE)`. Academic season runs Aug–Jul and is labeled by starting year, so spring 2025 events = `2024-25`.
- `tournament(id, clippd_tournament_id UNIQUE, season_id, name, venue, start_date, end_date)`
- `course(id, clippd_course_id UNIQUE, name)`
- `tournament_round(tournament_id, round_number, course_id, total_par, total_yards)` PK (tournament_id, round_number)
- `hole_par_yards(tournament_id, round_number, hole_number, par, yards)`
- `player(id, full_name UNIQUE, clippd_player_id UNIQUE NULL)`
- `roster_membership(player_id, season_id, source_url)` PK (player_id, season_id)
- `round_score(id, tournament_id, player_id, round_number, total_strokes)` UNIQUE (tournament_id, player_id, round_number)
- `hole_score(round_score_id, hole_number, strokes)` PK (round_score_id, hole_number), CHECK strokes 1–20
- Composite FKs use `ON DELETE CASCADE`.

Added by `237f7fc627f8` (additive; tested locally; pending approval for Neon):
- New tables:
  - `source_document(id, source, url, raw_path, sha256 UNIQUE, retrieved_at NULL, ingested_at)`
  - `school_team(id, clippd_school_id UNIQUE, name)`. Clippd ids are per gender; 3540 is UC Davis women.
  - `team_result(id, tournament_id, school_team_id, team_label, school_name_reported, position NULL, is_tied, rounds_counted, total_strokes NULL, total_to_par NULL, source_document_id)` UNIQUE (tournament_id, school_team_id, team_label)
  - `team_round_result(team_result_id, round_number, tournament_id, strokes, to_par)`
- New columns:
  - `tournament`: `is_complete`, `team_counting_scores`, `source_document_id`.
  - `tournament_round.status` (`ACTIVE`/`CANCELLED`).
  - `round_score`: `entry_type` (`team`/`individual`), `team_label`, `starting_hole`. Existing rows get `team`; checked against the raw pages.

Deferred: `ingest_run` (load history), the ranking snapshot, and field-level aggregates.

## Commands
```
uv sync --python 3.12
uv run pytest -q
uv run alembic upgrade head
uv run python -m asa_golf.ingest --roster data/roster/ucdavis_womens_golf_2024-25.json data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
```
Set `DATABASE_URL` (with the `postgresql+psycopg://` scheme) before running Alembic or ingest. The `.env` value contains `&`, so `source .env` silently fails unless the value is quoted.

After applying `237f7fc627f8` to a database that already holds the two 2025 events, fill the new columns without replacing rows. Pass the player pages first (they are the rounds' original source), then the team pages:
```
uv run python -m asa_golf.ingest --backfill --roster data/roster/ucdavis_womens_golf_2024-25.json data/raw/clippd/234273_2025_big_west_women_player.html data/raw/clippd/232994_2025_thompson_invitational_player.html data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
```
Expected result: 30 rounds updated, 26 team results, 78 team rounds, 22 school teams, 4 source documents. This was rehearsed on a local Postgres copy of the Neon state, including the downgrade.

## Data Loaded (2025, in Neon)
- 2025 Big West Women's Golf Championship (Clippd 234273): 5 players, 15 rounds, 270 holes, 1 excluded (substitute Elina Kuang).
- 2025 Dr. Donnis Thompson Invitational (Clippd 232994): 5 players, 15 rounds, 270 holes, 0 excluded.
- Totals: 2 tournaments, 5 players, 5 roster memberships, 30 round scores, 540 hole scores, 108 hole-par rows.
- Hole-sum mismatches: 0. Round totals equal hole sums in all 30 rounds.
- Courses: Spanish Trail Canyon/Lakes (`EB-USA-207`), par 72, 6,315 yards. Royal Kaanapali (`CD-USA-7081`), par 72, 5,993 yards.
- Kuang is on the roster but has no stored rounds (her 2025 entries are substitute rows).

## Clippd Notes
- No public JSON API.
  - The leaderboard is embedded in RSC chunks. Join the chunks, then use `raw_decode` from `{"playerLeaderboard":`.
  - The Partner API (`partner.scoreboard.clippd.com`) needs a Bearer key on every endpoint; keys are issued by Clippd to partners.
- Tournament metadata includes `gender` ("Women"), used as the ingest gate. It also includes `isComplete`, `numTeamScoring` (4), and `roundStatuses` (keyed by roundId, not in order).
- The team view `/tournaments/{id}/scoring/team` has both `playerLeaderboard` and `teamLeaderboard`. The player view has `teamLeaderboard: null`.
- Competitor schools and players appear in the same payload. Filter `schoolName == "UC Davis"` for players. Team rows hold no player data.
- Round IDs are 1–3 and match `courses[].roundId`. Per-round yardage can differ within an event.
- Shotgun starts are common. Use `rounds[].startingHole`, because hole 1 is not always played first.
- 2023-24 golfstat imports use course id `legacy` with a blank course name.
- `robots.txt` returns 404. **The ToS (`/information/tos`) §10.3 prohibit crawlers, robots and data-mining tools**, so bulk collection is paused pending permission or API access.
- `/teams` alone is not a valid route, but `/teams/3540` is the UC Davis women's team page.
  - `/teams/3540/schedule?season=2024…2027` lists events from 2023-24 on. The list renders client-side; earlier `season` values fall back to the current season.
  - `/results` and `/rankings` have no tournament index.

## Roster Notes
- Official rosters: `https://ucdavisaggies.com/sports/womens-golf/roster/{season}`, also reachable as `?season={season}`. Seasons 2021-22 through 2026-27 are available.
- Only 2024-25 is saved in `data/roster/`.
- Every UC Davis player in Clippd from 2023-24 on is on that season's official roster.
- The alias "Elvira Rastvortseva" → Elle Rastvortseva is unconfirmed and not applied.

## Gotchas
- Pydantic `model_copy(update=...)` skips validation. Pass real `date` objects in tests.
- SQLite does not enforce FKs unless `PRAGMA foreign_keys=ON`. Ingest deletes children explicitly.
- The roster file's season must match the season derived from the event dates, or ingest raises.
- A full ingest replaces round scores, so their ids change. Use `--backfill` to update loaded rounds in place.

## Open Items
1. Clippd access: request a Partner API key or written permission (ToS §10.3) before collecting the other 31 completed events.
   - The inventory, with ids, dates, courses and UC Davis finishes, is in `docs/data-sources.md` under Coverage.
2. Apply `237f7fc627f8` to Neon and run the backfill (see Commands). Pending approval.
3. Confirm the Elvira → Elle alias. Decide whether 231247's course (mislinked as Country Hills GC) should be overridden to Green Hills CC.
4. Save the 2023-24, 2025-26 and 2026-27 rosters in `data/roster/`. Let the CLI pick a roster per season.
5. 2021-22 and 2022-23 are not on Clippd. Official result PDFs give round totals only. Accept the gap or add the PDFs as a source.
6. Scorecard cross-check for one 2025 event.
7. `.gitignore` covers `.venv`, caches, and `.env`. Add `*.db` if local SQLite files appear.

## Working Preferences
- Keep changes surgical. Do not commit secrets. Use the Co-authored-by trailer on commits.
- Confirm before destructive or shared-state actions.
- Use markdown links for file references in responses.
