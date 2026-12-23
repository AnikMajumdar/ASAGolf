# ASA Golf: Project Summary

## Purpose
ASA Golf is a performance analytics platform for the UC Davis Women's Golf team. The project so far has:
- data collection, the database and ingestion;
- an analytics engine, with a command-line report;
- a read-only FastAPI backend (`docs/api/api-contract.md`) and a Next.js dashboard (Sprint 5), with authentication, authorization, rate limits and a staging mode prepared in Sprint 6.

The dashboard's requirements are in `docs/dashboard-requirements.md`. Hosting awaits the project manager's decision (`docs/hosting-comparison.md`).

## Rules
- UC Davis women's players only. Women's events only.
- Only courses the team played.
- No fabricated data. Synthetic data appears only in unit tests, clearly labelled, and never in a real database.
- Competitor data is kept at team/tournament level. No competitor player rows are stored or analysed.
- Primary (hole-level) dataset: seasons from 2022 onward; two 2025 events are loaded. Clippd covers 2023-24 onward (see Open Items). The separately approved `hist_*` storage preserves 2021-22 and 2022-23 round totals.
- Clippd is the only given data source.
  - Automated collection was approved before the ToS were reviewed.
  - ToS §10.3 prohibits crawlers, so the project manager has paused it until Partner API access or written permission is obtained.
  - Ingestion parses saved files only.
- The official UC Davis site is the roster authority.
- Round-total-only records (the 2021-22 and 2022-23 official PDFs) form a separate dataset in the `hist_*` tables and never enter hole-level analytics. All 17 events with an official PDF are loaded; 3 recap-only events are excluded (see `docs/historical-round-totals.md`).
- Unresolved identities (Linette Jun, Alexandra Tomita) are held by PM decision: no canonical player, results only in `hist_unresolved_player_*`.

## Approved Stack
- Python 3.12, Pydantic, SQLAlchemy 2.x (2.1 installed), Alembic, Neon PostgreSQL (server 18.7).
- Pandas was listed but is not used.
- The analytics statistics use the standard library only.
- API: FastAPI and uvicorn (local only), PyJWT (`pyjwt[crypto]`) for OIDC bearer tokens. Tests use FastAPI's test client with `httpx2` (dev dependency).
- Tooling: `uv` (system Python is 3.9, too old).

## Repository
- Remote: https://github.com/AnikMajumdar/ASAGolf.
  - `main` holds all merged work. PRs #1 (team results, analytics), #2 (rosters, API) and #3 (historical dataset) were merged in that order with merge commits on 2026-12-18 (`543d9d4`, `871439a`, `a4f274d`). PRs #4 (the PM's historical decisions) and #5 (Sprint 4: historical API, authentication, read-only role SQL) followed on 2026-12-20 (`39266b5`, `27f24bc`). On 2026-12-21 (Sprint 6) PR #6 (Sprint 5 API v1.2) was merged (`c446a06`), then the content of PR #7 (Sprint 5 dashboard) by the merge commit `dd2dc03`. PR #7's own record shows "closed": deleting its base branch after #6 merged closed it instead of retargeting it; the base branch was restored at the same commit, and `main` holds exactly the reviewed head `f67e030`. Sprint 6 work is on `feat/sprint6-production-readiness`.
  - New work goes on a branch from `main`, one pull request each. A branch that builds on another open branch targets that branch (a stacked PR) and is retargeted to `main` after it merges.
  - Merge only after the PM explicitly authorizes it, in stack order, with merge commits. Before each merge, check CI, the head SHA, review comments and mergeability.
  - Changes to a lower branch reach the branches above it by merging. Never rebase or force-push shared branches.
- Commits use Conventional Commits (`feat(scope): …`, `fix: …`, `docs: …`, `ci: …`). Do not add a `Co-authored-by` trailer: commits are attributed to AnikMajumdar only (owner's request, 2026-12-18).
- CI (`.github/workflows/ci.yml`) runs on every pull request and on pushes to `main`: secret scan (`scripts/check_secrets.sh`), ruff, mypy, pytest, then migrations and `tests/test_postgres.py` on PostgreSQL 18.7.
- `.env` holds `DATABASE_URL` (Neon owner) and `ASA_GOLF_API_DATABASE_URL` (the API's read-only role, since 2026-12-20). It is git-ignored and must never be committed or printed.
  - Load it with `uv run --env-file .env …`. The value contains `&`, so `source .env` silently fails.
- `.env.example` documents the variable. `postgresql+psycopg://` is the explicit scheme. With SQLAlchemy 2.1, plain `postgresql://` also selects psycopg 3.

### Layout
- `src/asa_golf/clippd.py`: parses saved Clippd tournament pages, which embed their data as Next.js RSC payloads.
  - It returns UC Davis player data (`parse_tournament`) and every school's team results (`parse_team_results`).
  - It handles substitutes, sentinel values, cancelled rounds, entry types, starting holes and `legacy` course keys.
- `src/asa_golf/schemas.py`: Pydantic validation of parsed data (18 holes, pars and yards sums, strokes 1–20, round and team totals).
- `src/asa_golf/models.py`: SQLAlchemy models (source of truth for the schema).
- `src/asa_golf/ingest.py`: roster matching, idempotent tournament and team ingest, the UC Davis best-N check, a non-destructive `--backfill`, and the CLI.
- `src/asa_golf/analytics/`: the analytics engine. Pure calculations with no database or web imports (a test enforces this).
  - `records.py`, `statistics.py`, `scoring.py`, `segments.py`, `holes.py`, `player_trends.py`, `team.py`.
  - See `docs/analytics.md`.
- `src/asa_golf/queries.py`: the only analytics code that reads the database.
  - It loads rounds of players on that season's roster, through their hole scores only.
  - It also loads team-level results.
- `src/asa_golf/report.py`: `python -m asa_golf.report` prints the analytics as text or JSON (read-only transaction).
- `src/asa_golf/api/`: the FastAPI app, contract v1.3 (25 GET routes under `/api/v1`; `docs/api/api-contract.md`).
  - **Requests:** lists can be paged and ordered; unknown query parameters are refused. Responses use the envelope and one error format, and sessions are read-only.
  - **Modules (Sprint 6):** `settings.py` (fail-closed `local`/`staging` configuration), `security.py` (authentication: `local` or Clerk OIDC tokens), `authorization.py` (roles admin, coach, analyst and athlete; deny by default; athletes off), `ratelimit.py`, `network.py`, `observability.py`.
  - **Running it:** `python -m asa_golf.api`.
- `src/asa_golf/analytics/round_totals.py`: round-total summary for historical players (each event is one cluster).
- `src/asa_golf/loads.py`: load history. Both loader CLIs record each run in `data_load`; a content fingerprint decides whether the data changed, and the API's `data_version` follows it.
- `src/asa_golf/data_quality.py`: documented, unresolved discrepancies (Royal Ka'anapali yardage) that the API attaches to the data.
- `frontend/`: the dashboard (Sprint 5): Next.js 16 App Router with Cache Components, TypeScript, Tailwind CSS v4, Recharts. Pages are Server Components that fetch the API server-side (`frontend/src/lib/api`, types generated from the API's OpenAPI spec; CI fails on drift). Tests: Vitest (unit and component) and Playwright (end-to-end on a SQLite database built from the repository's sources by `scripts/build_e2e_db.py`). Design system in `docs/design-system.md`, architecture in `docs/architecture.md`.
- `alembic/`: migrations `8007b6d10455` (initial), `237f7fc627f8` (team results and round details), `37671f2ff250` (historical round totals) and `c364d60a1537` (load history and three lookup indexes). All four are applied to Neon (`c364d60a1537` on 2026-12-21, after a verified backup and a rehearsal).
- `src/asa_golf/historical/`: `pdf_records.py` parses the official 2021-23 PDFs into reviewable JSON records (deterministic, with a competitor-name privacy audit); `load.py` re-validates them and loads accepted records into the `hist_*` tables.
- `data/roster/ucdavis_womens_golf_{season}.json`: official rosters for 2021-22 through 2026-27.
  - Each entry has the canonical name, the printed name (when it differs), the official profile link and the source URL.
- `data/roster/aliases.json`: the one alias registry (source spelling → canonical player). The roster loader applies it to every season.
- `data/raw/clippd/`: raw HTML for the two 2025 events (`*_player.html` and `*_team.html`).
- `data/raw/ucdavis/`: the 17 official result PDFs, schedule pages, download log and recap classification. `data/historical/round_totals/`: the generated records. `data/historical/review_decisions.json`: review decisions (applied) and proposals (awaiting the PM).
- `docs/data-sources.md`: sources, coverage audit and roster completeness, known discrepancies, ingestion rules and schema.
- `docs/clippd-access.md`: Clippd's terms, contact, the drafted access request and its status log.
- `docs/analytics.md`: metric definitions, formulas, statistical methods, limitations, and how to run the analytics.
- `docs/index.md` lists every document (architecture, data dictionary, API contract, security, operations, deployment, testing, contributing, runbooks, decisions, hosting comparison, Sprint 6 audit).
- `docs/validation-2025.md`: the 2025 data checked against official UC Davis recaps, plus the statistical methods review.
- `docs/historical-round-totals.md`: the 2021-23 round-total dataset: schema, validation, identity decisions and the status of every event.
- `docs/dashboard-requirements.md`: dashboard metrics, endpoints, charts, filters and limitations.
- `tests/`:
  - `test_clippd_ingest.py`: ingestion, team results, backfill, and the name alias.
  - `test_analytics_*.py`: the engine, using synthetic data from `synthetic_rounds.py`.
  - `test_analytics_queries_report.py`: integration on the saved 2025 pages in SQLite, plus the no-database-imports check.
  - `test_api.py`: every API route including `/historical`, input validation, missing records, an empty database, database failures, the local-only guard, held identities only in `unresolved_entries`, and scans for competitor names (Clippd pages and historical PDFs).
  - `test_api_auth.py`: OIDC tokens (valid, expired, wrong issuer/audience, other key, HMAC, unsigned), roles, provider outage, fail-closed settings.
  - `test_api_security.py` (with `role_sql.py`): the documented read-only role SQL grants exactly the application tables.
  - `test_analytics_round_totals.py`: event clustering and par handling of round totals.
  - `test_rosters.py`: roster files and the alias registry.
  - `test_historical.py`: byte-identical regeneration of the records, alias provenance, held identities, validation, duplicates, review decisions and idempotent loading.
  - `test_postgres.py` (marked `postgres`, skipped unless `ASA_GOLF_TEST_DATABASE_URL` names a disposable test database): migrations up/check/down/up, idempotent ingest, constraints, and the read-only transactions of the report and API on real PostgreSQL. It also covers the historical API, and runs the documented read-only role SQL on PostgreSQL. Fixtures are in `conftest.py`.

## Schema (Postgres, Neon at `c364d60a1537`; full definitions in `docs/data-dictionary.md`)
- `season(id, label UNIQUE, start_year UNIQUE)`. Seasons run Aug–Jul and are labelled by starting year, so spring 2025 = `2024-25`.
- `source_document(id, source, url, raw_path, sha256 UNIQUE, retrieved_at NULL, ingested_at)`
- `tournament(id, clippd_tournament_id UNIQUE, season_id, name, venue, start_date, end_date, is_complete, team_counting_scores, source_document_id)`
- `course(id, clippd_course_id UNIQUE, name)`
- `tournament_round(tournament_id, round_number, course_id, total_par, total_yards, status ACTIVE|CANCELLED)` PK (tournament_id, round_number)
- `hole_par_yards(tournament_id, round_number, hole_number, par, yards)`
- `player(id, full_name UNIQUE, clippd_player_id UNIQUE NULL)`
- `roster_membership(player_id, season_id, source_url)` PK (player_id, season_id)
- `round_score(id, tournament_id, player_id, round_number, total_strokes, entry_type team|individual, team_label, starting_hole)` UNIQUE (tournament_id, player_id, round_number)
- `hole_score(round_score_id, hole_number, strokes)` PK (round_score_id, hole_number), CHECK strokes 1–20
- `school_team(id, clippd_school_id UNIQUE, name)`. Clippd ids are per gender; 3540 is UC Davis women.
- `team_result(id, tournament_id, school_team_id, team_label, school_name_reported, position, is_tied, rounds_counted, total_strokes, total_to_par, source_document_id)` UNIQUE (tournament_id, school_team_id, team_label)
- `team_round_result(team_result_id, round_number, tournament_id, strokes, to_par)`
- Composite FKs use `ON DELETE CASCADE`.

- Historical round totals (`hist_event`, `hist_team_result`/`hist_team_round`, `hist_player_result`/`hist_player_round`, `hist_unresolved_player_result`/`_round`): see `docs/historical-round-totals.md`. Player rows reference `roster_membership(player_id, season_id)`; held identities have no player link.

- `data_load`: the load history (migration `c364d60a1537`; `asa_golf/loads.py`).

Deferred: ranking snapshots and field-level hole aggregates.

## Commands
```
uv sync --python 3.12
uv run pytest -q                    # PostgreSQL tests are skipped without ASA_GOLF_TEST_DATABASE_URL
uv run ruff check . && uv run mypy && bash scripts/check_secrets.sh
ASA_GOLF_TEST_DATABASE_URL=postgresql+psycopg://postgres@localhost:5432/asa_golf_test uv run pytest -q -m postgres
uv run --env-file .env alembic current   # read-only
uv run --env-file .env alembic check     # read-only: models vs database
uv run --env-file .env alembic upgrade head
uv run --env-file .env python -m asa_golf.ingest --roster data/roster/ucdavis_womens_golf_2024-25.json data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
uv run --env-file .env python -m asa_golf.report --season 2024-25 [--player "Vani Karimanal"] [--format json --output report.json]
uv run --env-file .env python -m asa_golf.api            # API on http://127.0.0.1:8000, docs at /api/v1/docs
```

`--backfill` fills columns added after a tournament was loaded, without replacing rows. It was run on Neon on 2026-12-18:
```
uv run --env-file .env python -m asa_golf.ingest --backfill --roster data/roster/ucdavis_womens_golf_2024-25.json data/raw/clippd/234273_2025_big_west_women_player.html data/raw/clippd/232994_2025_thompson_invitational_player.html data/raw/clippd/234273_2025_big_west_women_team.html data/raw/clippd/232994_2025_thompson_invitational_team.html
```

## Data Loaded (Neon)
- 2025 Big West Women's Golf Championship (Clippd 234273): 5 players, 15 rounds, 270 holes, 1 excluded (substitute Elina Kuang). UC Davis 2nd of 9 (881, +17).
- 2025 Dr. Donnis Thompson Invitational (Clippd 232994): 5 players, 15 rounds, 270 holes. UC Davis T11 of 17 (880, +16).
- Totals:
  - 2 tournaments, 5 players, 5 roster memberships, 30 round scores, 540 hole scores, 108 hole-par rows;
  - 22 school teams, 26 team results, 78 team round results.
- Historical round totals (loaded 2026-12-18): 17 events, 244 team results (706 team rounds), 81 player results (229 rounds), 8 held results (24 rounds). Seasons 2021-22 and 2022-23 and 5 more roster players (12 memberships) came with them.
- Totals across both datasets: 3 seasons, 10 players, 17 roster memberships, 21 source documents.
- Starting holes: 15 rounds on hole 1 (Big West), and 15 shotgun rounds on holes 8, 9 and 10 (Thompson).
- Courses: Spanish Trail Canyon/Lakes (`EB-USA-207`), par 72, 6,315 yards. Royal Kaanapali (`CD-USA-7081`), par 72, 5,993 yards.

## Clippd Notes
- No public JSON API.
  - The leaderboard is embedded in RSC chunks. Join the chunks, then use `raw_decode` from `{"playerLeaderboard":`.
  - The Partner API (`partner.scoreboard.clippd.com`) needs a Bearer key on every endpoint; keys are issued by Clippd to partners.
- Tournament metadata includes `gender` (the ingest gate), `isComplete`, `numTeamScoring` (4), and `roundStatuses` (keyed by roundId).
- The team view `/tournaments/{id}/scoring/team` has both the player and team leaderboards. The player view has `teamLeaderboard: null`.
- Shotgun starts are common. Use `rounds[].startingHole`, because hole 1 is not always played first.
- 2023-24 golfstat imports use course id `legacy` with a blank course name.
- Event 231247: the leaderboard says Country Hills GC, but the tournament record says Green Hills CC. The source course is kept as reported (see `docs/data-sources.md`).
- `robots.txt` returns 404. ToS §10.3 prohibits crawlers. No further collection without permission.

## Roster Notes
- Official rosters: `https://ucdavisaggies.com/sports/womens-golf/roster?season={season}`. Files for 2021-22 through 2026-27 are saved in `data/roster/` (retrieved 2026-12-18). Neon has memberships for players with loaded results in 2021-22, 2022-23 and 2024-25.
- Every UC Davis player in Clippd from 2023-24 on is on that season's official roster.
- Aliases live only in `data/roster/aliases.json`:
  - "Abigail Leighton" → Abby Leighton;
  - "Elvira Rastvortseva" → Elle Rastvortseva (confirmed 2026-12-18);
  - `Yu "Yoyo" Bai` → Yu Bai;
  - "Marina Mata De La Barata" → Marina Mata (approved 2026-12-18, verified against the official recaps).
- A roster entry must use the canonical name; loading fails otherwise.
- The official site's player ids change every season, so they are not identities.

## Gotchas
- Pydantic `model_copy(update=...)` skips validation. Pass real `date` objects in tests.
- SQLite does not enforce FKs unless `PRAGMA foreign_keys=ON`. Ingest deletes children explicitly.
- The roster file's season must match the season derived from the event dates, or ingest raises.
- A full ingest replaces round scores, so their ids change. Use `--backfill` to update loaded rounds in place.
- Team results are updated in place on (tournament, school, team label), so their ids stay stable.
- Analytics intervals need at least 3 independent clusters. With fewer, estimates are `insufficient` (no interval).
- The raw start-vs-finish difference includes hole difficulty. Use `finish_minus_start_within_hole`, which needs holes played in both positions (shotgun starts).

## Open Items
1. Clippd access: a Partner API key or written permission (ToS §10.3) is needed before collecting the other 31 completed events. The PM will send the drafted request from an official UC Davis account (status log in `docs/clippd-access.md`). Collection stays paused, and no permission is assumed until Clippd replies in writing. No reply as of 2026-12-20.
2. Historical round totals: all 17 events with an official PDF are loaded (the PM approved the last three on 2026-12-18; `data/historical/review_decisions.json`). 3 recap-only 2022-23 events need official result documents.
3. An official hole-by-hole scorecard for one 2025 event, and the Royal Ka'anapali tournament yardage (5,993 stored vs 6,013 in the recap). PM decision: the host school's (University of Hawaiʻi at Mānoa) official tournament scorecard is the primary source; the value stays flagged and unchanged until it confirms the set-up (`docs/validation-2025.md`). The PM does not have it (2026-12-20). Official PDFs cannot fill the 2023-24 to 2025-26 gap (coverage audit in `docs/data-sources.md`).
4. Deployment (Sprint 7, 2026-12-23): the dashboard and the API run on Vercel with Clerk sign-in (`docs/deployment.md`, `docs/sprint-7-mvp.md`). Done before it: migration `c364d60a1537` and its grant, the Neon Data API grants revoked, staging mode, authorization, rate limits, CI scans (Sprint 6); the read-only role's password rotated and a verified backup (2026-12-23). Open, for the project manager or an owner:
   - confirm Vercel Hobby's use terms (or move to Pro);
   - give the real users their roles in Clerk (sign-up is open since 2026-12-23; new accounts see no data);
   - athlete access;
   - turning off the Neon Data API and Neon Auth (console);
   - branch protection on `main`;
   - a Clerk production instance, which needs a domain the project owns.
5. A true field scoring average per round (tournament-level aggregate) needs a schema change; it would replace the team-score proxy.
6. Mixed-effects models once there is enough data (see `docs/analytics.md`).
7. `.gitignore` covers `.venv`, caches, `.env`, `.e2e/` (local SQLite test databases) and coverage output.

## Working Preferences
- Keep changes surgical. Do not commit secrets. Use Conventional Commits without a `Co-authored-by` trailer.
- Confirm before destructive or shared-state actions. Do not merge without approval, and never force-push shared branches.
- Use markdown links for file references in responses.
