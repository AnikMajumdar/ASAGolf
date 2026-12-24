# ASA Golf: The Seasons Without Data (2023-24, 2025-26, 2026-27)

Status: 2026-12-24 (Sprint 8). Phase 3 of `docs/sprint-8-operational-deployment.md`. The event-by-event inventory is generated from the saved official pages: `data/historical/season_inventory/inventory.md` (and `.json`), by `scripts/season_inventory.py`.

**Result: no results could be loaded for any of the three seasons from a source that is approved today.** The tournament inventory, the rosters and every gap are now recorded, with provenance. Loading results needs one of the decisions in "Decisions for the project manager". Nothing was estimated, inferred or filled in.

## What was checked

1. **The database** (read-only role, 2026-12-24): no season row, tournament, round-total event or roster membership exists for 2023-24, 2025-26 or 2026-27. Nothing needed removing or re-importing.
2. **Official UC Davis schedules** (the approved fallback source): the three season pages were saved byte for byte on 2026-12-24 (`data/raw/ucdavis/schedule/`, SHA-256 and time in `retrieved.json`) and read for every event, date, venue, results column and linked document.
3. **Official rosters:** already saved for all three seasons (`data/roster/`, retrieved 2026-12-18).
4. **Clippd:** the access request's log (`docs/clippd-access.md`) has no record that the request was ever sent, and no reply is recorded. Collection stays paused; nothing was collected.
5. **Result links on the official schedule:** recorded, not followed. They point to Golfstat and Clippd, neither of which is an approved source.

## Per-season summary

| | 2023-24 | 2025-26 | 2026-27 |
|---|---|---|---|
| Events on the official schedule | 10: 9 completed, 1 canceled (Beach Invitational) | 10, all completed | 10: 4 completed (fall 2026), 6 not played yet (Feb to Apr 2027) |
| Official UC Davis result documents | None | None | None |
| What the schedule prints for completed events | The team's standing after each day (e.g. "9th of 15") | The team's standing after each day (e.g. "5th out of 16") | Standing **and the team's round scores** (e.g. "7th Of 17 (286-299-296 - 881, +17)") |
| Individual (player) results from an approved source | None | None | None |
| Other result links on the schedule | None | Golfstat (1 event), Clippd (3 events) | None yet |
| Official recaps (narrative) | 10 | 10 | 4 |
| Clippd (not collected) | 9 completed events | 10 | 4 |
| Official roster | 8 players | 8 players | 7 players |
| Loaded in ASA Golf | Nothing | Nothing | Nothing |

### Tournament inventories

**2023-24:** Badger Invitational (Sep 17-19), Coeur d'Alene Resort Collegiate Invitational (Sep 24-26), New Mexico State Golf Iconic Classic (Oct 9-11), Rainbow Wahine Invitational (Oct 23-25), Beach Invitational (Feb 12, **canceled**), Battle at the Boundary (Feb 12-13, home), The Causeway Invitational (Feb 26-27), Silicon Valley Invitational (Mar 11-12), Fresno State Classic (Mar 25-26), The Big West Championship (Apr 14-16).

**2025-26:** Leadership and Golf Invitational (Sep 15-16), Colonel Wollenberg Ram Classic (Sep 22-23), Marilynn Smith Sunflower Invitational (Oct 6-7), Stanford Intercollegiate (Oct 17-19), San Diego State Classic (Feb 9-10), Causeway Invitational (Feb 23-24), Juli Inkster Invitational (Mar 9-10), Silicon Valley Showcase (Mar 30-31), Chevron Silverado Showdown (Apr 6-8), Big West Championships (Apr 19-21).

**2026-27:** played: Leadership and Golf Invitational (Sep 14-15), Ben Connell Ram Classic (Sep 21-22), Marilynn Smith Sunflower Invitational (Oct 5-6), Stanford Intercollegiate (Oct 16-18). Scheduled: Alice and John Wallace Classic (Feb 13-15), Causeway Invitational (Feb 22-23), Juli Inkster Invitational (Mar 9-10), Dr. Donnis Thompson Invitational (Mar 22-24), Chevron Silverado Showdown (Apr 5-7), Mountain West Championships (Apr 20-22). UC Davis plays its conference championship in the Mountain West from 2026-27.

Venues, standings as printed, and links for every event: `data/historical/season_inventory/inventory.md`.

### Missing results (every completed event)

All 9 completed 2023-24 events, all 10 2025-26 events and the 4 completed 2026-27 events lack loadable results: **23 events**. Reason for each: no official UC Davis result document exists, the only complete sources (Clippd, Golfstat) are not approved, and the schedule's results column is not an approved results source (it was used only as metadata so far). The 6 unplayed 2026-27 events are not gaps yet.

### Player coverage

Every rostered player of the three seasons is without loaded results (8, 8 and 7 players; names in the inventory). Identity stays with the official rosters; a future load must match each printed name to that season's roster, with evidenced aliases only (for example `Yu "Yoyo" Bai` is Yu Bai, already listed in the 2025-26 and 2026-27 rosters).

## Provenance

| Item | Source | Saved as | Integrity |
|---|---|---|---|
| 2023-24 schedule | https://ucdavisaggies.com/sports/womens-golf/schedule/2023-24 | `data/raw/ucdavis/schedule/2023-24.html` | SHA-256 in `retrieved.json`; the script refuses a changed file |
| 2025-26 schedule | …/schedule/2025-26 | `…/2025-26.html` | As above |
| 2026-27 schedule | …/schedule/2026-27 | `…/2026-27.html` | As above |
| Rosters | …/roster?season=… | `data/roster/ucdavis_womens_golf_<season>.json` | Retrieved 2026-12-18 |

## Import and validation results

No import was run: there is nothing approved to import. Validation that ran:
- The inventory reproduces the 2026-12-18 coverage audit exactly (10, 10 and 10 events; 1 canceled in 2023-24; 4 played in 2026-27; no official result documents).
- The saved pages' checksums match their retrieval record.
- `tests/test_historical.py` checks the row reader on the saved 2025-26 and 2026-27 pages.
- The database holds no row for these seasons (checked through the read-only role).

## Decisions for the project manager

Clippd is the approved source in principle, but it needs written permission (Terms §10.3), and an unapproved source cannot be used. In order of how much each would fill:

| # | Option | Would provide | Cost and risk | Needs |
|---|---|---|---|---|
| 1 | **Send the Clippd request** (`docs/clippd-access.md`; the follow-up if it was already sent two weeks ago) | Everything for all three seasons: hole-by-hole UC Davis rounds and every team's round totals, in the format ASA Golf already loads | No code beyond running the existing loaders; depends on Clippd's answer and terms | The PM to send it from an official UC Davis account, and to record the date |
| 2 | **Golfstat** (results.golfstat.com, linked from the official schedule for some events) | Team and individual round totals for events scored there | A new parser; Golfstat's terms must be read first | PM approval of the source after a terms review |
| 3 | **Conference and host-school result documents** (Big West 2024 and 2026, Mountain West 2027, host athletics sites) | Official round totals for some events, like the 2021-23 PDFs | The existing PDF approach, event by event; coverage unknown | PM approval of each source |
| 4 | **The official schedule's results column** as a limited, clearly labelled dataset | 2026-27: the team's three round scores, total and standing for 4 events. 2023-24 and 2025-26: the team's standing only (19 events) | No field scores, so no "strokes versus the field"; no players. Needs a small schema and display change so that partial events are never shown as complete | PM approval of the new use of an approved source |
| 5 | **Official recaps** (narrative) | Some players' scores, as written | Narrative and incomplete; the project's rule today is that no statistics are taken from recaps | A change of that rule; not recommended |

Recommendation: option 1 now (it is the only route to complete data), and option 4 only if a partial view is worth the extra design work before Clippd answers. Until a decision, these seasons appear in the dashboard as "no data", which is accurate.
