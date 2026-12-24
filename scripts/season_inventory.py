"""Inventory of the seasons without data (2023-24, 2025-26, 2026-27), from official UC Davis sources only.

    uv run python scripts/season_inventory.py                                 # from the saved pages and rosters
    uv run --env-file .env python scripts/season_inventory.py --database      # also what the database holds

Reads the saved official schedule pages (data/raw/ucdavis/schedule/<season>.html, with their retrieval record in
retrieved.json) and the official rosters (data/roster/), and writes data/historical/season_inventory/inventory.json
and inventory.md. It fetches nothing and loads nothing. What the schedule prints in its results column (the team's
standing after each day and, from 2026-27, its round scores) is recorded exactly as printed, for the project
manager's decision on sources (docs/historical-seasons-2023-27.md); it is not a loaded result.
"""

import argparse
import hashlib
import json
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

from asa_golf.historical.schedule import SITE, schedule_file, schedule_rows

SEASONS = ("2023-24", "2025-26", "2026-27")
OUT = Path("data/historical/season_inventory")
RETRIEVED = Path("data/raw/ucdavis/schedule/retrieved.json")
MONTHS = {name: number for number, name in enumerate(
    ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"), start=1)}
STANDING = re.compile(r"^(T)?(\d+)(?:st|nd|rd|th)?\s+(?:of|out of)\s+(\d+)", re.IGNORECASE)
SCORES = re.compile(r"\(([\d\s-]+?)(?:\s+-\s+(\d+))?,\s*([+-]?\d+|E)\)")
UC_DAVIS_HOSTS = ("ucdavisaggies.com", "dxbhsrqyrr690.cloudfront.net")


def row_date(row: dict, season: str) -> tuple[str, bool]:
    """The row's date and whether the page printed it in full; otherwise the year follows from the season."""
    if row["date"]:
        return row["date"], True
    match = re.match(r"([A-Z][a-z]{2}) (\d{1,2})", row["date_label"] or "")
    if match is None:
        raise ValueError(f"{season}: a schedule row has no readable date ({row['date_label']!r})")
    month, start_year = MONTHS[match[1]], int(season[:4])
    return date(start_year if month >= 8 else start_year + 1, month, int(match[2])).isoformat(), False


def printed_result(value: str | None) -> dict | None:
    """The results column as printed, split into its parts where the page gives them. Nothing is derived."""
    if not value:
        return None
    parsed: dict = {"printed": value}
    if value.strip().lower() in ("canceled", "cancelled"):
        return {**parsed, "canceled": True}
    standing = STANDING.match(value.strip())
    if standing:
        parsed.update(position=int(standing[2]), tied=bool(standing[1]), field_size=int(standing[3]))
    scores = SCORES.search(value)
    if scores:
        parsed.update(team_round_strokes=[int(part) for part in scores[1].split("-") if part.strip()],
                      team_total_strokes=int(scores[2]) if scores[2] else None, team_to_par_printed=scores[3])
    return parsed


def link(href: str, label: str) -> dict:
    url = SITE + href if href.startswith("/") else href
    host = urlparse(url).hostname or ""
    return {"label": label, "url": url, "host": host,
            "official_uc_davis_document": host.endswith(UC_DAVIS_HOSTS) and "/documents/" in url}


def season_events(season: str, root: Path) -> list[dict]:
    page = (root / schedule_file(season)).read_text(encoding="utf-8")
    events: list[dict] = []
    for row in schedule_rows(page):
        if events and events[-1]["event_name"] == row["row_name"]:
            events[-1]["_rows"].append(row)
        else:
            events.append({"event_name": row["row_name"], "_rows": [row]})
    for event in events:
        rows = event.pop("_rows")
        dated = [row_date(row, season) for row in rows]
        results = [printed_result(row["result"]) for row in rows]
        played = [r for r in results if r and not r.get("canceled")]
        event.update(
            dates=[d for d, _ in dated], start_date=min(d for d, _ in dated), end_date=max(d for d, _ in dated),
            dates_printed_in_full=all(full for _, full in dated),
            location=next((row["location"] for row in rows if row["location"]), None), home_away=rows[0]["home_away"],
            status="canceled" if results and all(r and r.get("canceled") for r in results)
            else "completed" if played else "not played yet",
            schedule_results_by_day=[{"date": d, "result": r} for (d, _), r in zip(dated, results)],
            final_standing_printed=played[-1] if played else None,
            result_links=list({lk["url"]: lk for row in rows for lk in (link(h, label) for h, label in row["docs"])}.values()),
            recap_urls=list(dict.fromkeys(SITE + u if u.startswith("/") else u for row in rows for u in row["recaps"])),
            schedule_game_ids=[row["game_id"] for row in rows],
        )
    return events


def roster(season: str, root: Path) -> dict:
    path = Path("data/roster") / f"ucdavis_womens_golf_{season}.json"
    data = json.loads((root / path).read_text(encoding="utf-8"))
    return {"file": str(path), "source_url": data["source_url"], "retrieved_on": data["retrieved_on"],
            "players": [p["full_name"] for p in data["players"]]}


def database_counts(url: str) -> dict[str, dict[str, int]]:
    """Hole-level tournaments and round-total events stored per season, read in a read-only transaction."""
    engine = create_engine(url)
    with engine.connect() as connection:
        connection.execute(text("SET TRANSACTION READ ONLY"))
        rows = connection.execute(text(
            "SELECT s.label, (SELECT count(*) FROM tournament t WHERE t.season_id = s.id), "
            "(SELECT count(*) FROM hist_event h WHERE h.season_id = s.id), "
            "(SELECT count(*) FROM roster_membership m WHERE m.season_id = s.id) FROM season s")).all()
    engine.dispose()
    found = {label: {"hole_level_tournaments": t, "round_total_events": h, "roster_memberships": m}
             for label, t, h, m in rows}
    empty = {"hole_level_tournaments": 0, "round_total_events": 0, "roster_memberships": 0}
    return {season: found.get(season, empty) for season in SEASONS}


def summary(events: list[dict]) -> dict:
    hosts = Counter(lk["host"] for e in events for lk in e["result_links"] if not lk["official_uc_davis_document"])
    return {
        "events": len(events),
        "completed": sum(e["status"] == "completed" for e in events),
        "canceled": sum(e["status"] == "canceled" for e in events),
        "not_played_yet": sum(e["status"] == "not played yet" for e in events),
        "with_official_uc_davis_result_document": sum(any(lk["official_uc_davis_document"] for lk in e["result_links"])
                                                      for e in events),
        "with_printed_team_round_scores": sum(bool((e["final_standing_printed"] or {}).get("team_round_strokes"))
                                              for e in events),
        "with_printed_standing_only": sum(bool(e["final_standing_printed"])
                                          and not e["final_standing_printed"].get("team_round_strokes")
                                          for e in events),
        "with_official_recaps": sum(bool(e["recap_urls"]) for e in events),
        "result_links_elsewhere_by_host": dict(sorted(hosts.items())),
    }


def markdown(inventory: dict) -> str:
    lines = ["# Seasons without data: inventory from official UC Davis sources", "",
             "Generated by `scripts/season_inventory.py` from the saved official schedule pages and rosters. Standings "
             "and scores are **as printed** in the schedule's results column; none of them is loaded. Analysis and "
             "decisions: `docs/historical-seasons-2023-27.md`.", ""]
    for season, data in inventory["seasons"].items():
        s, db = data["summary"], data["database"]
        lines += [f"## {season}", "",
                  f"- **Schedule:** {data['schedule']['url']} (saved {data['schedule']['retrieved_at_utc']}, "
                  f"sha256 `{data['schedule']['sha256'][:12]}…`)",
                  f"- **Events:** {s['events']} ({s['completed']} completed, {s['canceled']} canceled, "
                  f"{s['not_played_yet']} not played yet)",
                  f"- **Official UC Davis result documents:** {s['with_official_uc_davis_result_document']}. "
                  f"Team round scores printed in the schedule: {s['with_printed_team_round_scores']}; standing only: "
                  f"{s['with_printed_standing_only']}. Recaps: {s['with_official_recaps']}",
                  "- **Result links to other sites:** "
                  + (", ".join(f"{h} ({n})" for h, n in s["result_links_elsewhere_by_host"].items()) or "none"),
                  f"- **Roster ({len(data['roster']['players'])}):** {', '.join(data['roster']['players'])}",
                  "- **In the database:** " + ("not checked" if db is None else
                                               f"{db['hole_level_tournaments']} hole-level tournaments, "
                                               f"{db['round_total_events']} round-total events, "
                                               f"{db['roster_memberships']} roster memberships"),
                  "", "| Dates | Event | Venue | Status | Final standing as printed | Team rounds as printed | "
                  "Result links |", "|---|---|---|---|---|---|---|"]
        for e in data["events"]:
            final = e["final_standing_printed"] or {}
            rounds = final.get("team_round_strokes")
            links = ", ".join(sorted({lk["host"] for lk in e["result_links"]})) or "—"
            when = e["start_date"] if e["start_date"] == e["end_date"] else f"{e['start_date']} to {e['end_date']}"
            lines.append(f"| {when}{'' if e['dates_printed_in_full'] else ' (scheduled)'} | {e['event_name']} | "
                         f"{e['location'] or '—'} | {e['status']} | {final.get('printed', '—')} | "
                         f"{'-'.join(map(str, rounds)) if rounds else '—'} | {links} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--database", action="store_true",
                        help="count what the database holds (ASA_GOLF_API_DATABASE_URL, the read-only role)")
    args = parser.parse_args()
    root = Path(".")
    retrieved = json.loads(RETRIEVED.read_text(encoding="utf-8"))
    counts = database_counts(os.environ["ASA_GOLF_API_DATABASE_URL"]) if args.database else None
    seasons = {}
    for season in SEASONS:
        page = root / schedule_file(season)
        record = retrieved[season]
        digest = hashlib.sha256(page.read_bytes()).hexdigest()
        if digest != record["sha256"]:
            raise SystemExit(f"{page} differs from its retrieval record")
        events = season_events(season, root)
        seasons[season] = {
            "schedule": {"url": record["url"], "file": str(schedule_file(season)), "sha256": digest,
                         "retrieved_at_utc": record["retrieved_at_utc"]},
            "roster": roster(season, root), "events": events, "summary": summary(events),
            "database": counts[season] if counts else None,
        }
    inventory = {"generated_by": "scripts/season_inventory.py", "seasons": seasons}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "inventory.json").write_text(json.dumps(inventory, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (OUT / "inventory.md").write_text(markdown(inventory) + "\n", encoding="utf-8")
    for season, data in seasons.items():
        print(season, data["summary"])


if __name__ == "__main__":
    main()
