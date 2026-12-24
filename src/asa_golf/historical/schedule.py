"""Parse saved official UC Davis (Sidearm) women's golf schedule pages. Standard library only."""

from __future__ import annotations

import html as htmllib
import re
from datetime import datetime
from pathlib import Path

SITE = "https://ucdavisaggies.com"
CDN = "https://dxbhsrqyrr690.cloudfront.net/sidearm.nextgen.sites/ucdavisaggies.com"
SCHEDULE_DIR = Path("data/raw/ucdavis/schedule")  # saved pages, relative to the repository root

SEASONS = {
    "2021-22": {"schedule_url": f"{SITE}/sports/womens-golf/schedule/2021-22"},
    "2022-23": {"schedule_url": f"{SITE}/sports/womens-golf/schedule/2022-23"},
}

_TOURNAMENT_RE = re.compile(r'<div class="sidearm-schedule-tournament"[^>]*>\s*<p[^>]*>(.*?)</p>', re.S)
_GAME_START_RE = re.compile(r'<li[^>]*class="sidearm-schedule-game [^"]*"[^>]*>')


def schedule_file(season: str) -> Path:
    """The saved schedule page of a season, relative to the repository root."""
    return SCHEDULE_DIR / f"{season}.html"


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", htmllib.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _first(pattern: str, block: str) -> str | None:
    m = re.search(pattern, block, re.S)
    return _text(m.group(1)) if m else None


def _required(pattern: str, block: str) -> str:
    m = re.search(pattern, block, re.S)
    if m is None:
        raise ValueError(f"schedule row has no match for {pattern!r}")
    return m.group(1)


def slugify(value: str) -> str:
    value = value.lower().replace("'", "")
    return re.sub(r"[^a-z0-9]+", "-", value).strip("-")


def _parse_game(block: str) -> dict:
    cls = _required(r'class="(sidearm-schedule-game [^"]*)"', block)
    toggle = _first(r"Hide/Show Additional Information For (.*?)</button>", block)
    iso_date = None
    if toggle and " - " in toggle:
        iso_date = datetime.strptime(toggle.rsplit(" - ", 1)[1].strip(), "%B %d, %Y").date().isoformat()
    recaps, docs = [], []
    for li_class, inner in re.findall(r'<li class="(sidearm-schedule-game-links-[^"]*)">(.*?)</li>', block, re.S):
        a = re.search(r'<a[^>]*href="([^"]+)"[^>]*>(.*?)</a>', inner, re.S)
        if not a:
            continue
        href, label = htmllib.unescape(a.group(1)), _text(a.group(2))
        if li_class.startswith("sidearm-schedule-game-links-recap"):
            recaps.append(href)
        elif li_class.startswith("sidearm-schedule-game-links-gamefile"):
            docs.append((href, label))
    return {
        "game_id": _required(r'data-game-id="(\d+)"', block),
        "date_label": _first(r'sidearm-schedule-game-opponent-date[^>]*>\s*<span>(.*?)</span>', block),
        "date": iso_date,
        "row_name": _first(r'sidearm-schedule-game-opponent-name">(.*?)</div>', block),
        "home_away": next((k for k in ("home", "away", "neutral") if f"sidearm-schedule-{k}-game" in cls), "unknown"),
        "location": _first(r'sidearm-schedule-game-location">\s*<span>(.*?)</span>', block),
        "result": _first(r'sidearm-schedule-game-result[^>]*>(.*?)</div>', block),
        "recaps": list(dict.fromkeys(recaps)),
        "docs": list(dict.fromkeys(docs)),
    }


def schedule_rows(page: str) -> list[dict]:
    """Every row of a saved schedule page, in page order, without the tournament wrappers that `parse_schedule` needs.
    From 2025-26 the official pages wrap the whole season in one wrapper, and rows of events not yet played have no
    full date (`date` is None; `date_label` keeps the printed day)."""
    rows = []
    for gm in _GAME_START_RE.finditer(page):
        end = page.find("</li>", page.find("sidearm-schedule-game-toggle", gm.start())) + len("</li>")
        rows.append(_parse_game(page[gm.start():end]))
    return rows


def parse_schedule(season: str, root: Path = Path(".")) -> list[dict]:
    """Return one dict per tournament (multi-day rows merged) in schedule order."""
    page = (root / schedule_file(season)).read_text(encoding="utf-8")
    tournaments = [(m.start(), _text(m.group(1))) for m in _TOURNAMENT_RE.finditer(page)]
    events: list[dict] = []
    by_start: dict[int, dict] = {}
    for gm in _GAME_START_RE.finditer(page):
        end = page.find("</li>", page.find("sidearm-schedule-game-toggle", gm.start())) + len("</li>")
        game = _parse_game(page[gm.start():end])
        owner = [t for t in tournaments if t[0] < gm.start()]
        if not owner:
            raise ValueError(f"{season}: schedule row {game['game_id']} is outside a tournament wrapper")
        t_start, t_name = owner[-1]
        if t_start not in by_start:
            by_start[t_start] = {"season": season, "tournament_header": t_name, "rows": []}
            events.append(by_start[t_start])
        by_start[t_start]["rows"].append(game)

    for ev in events:
        rows = ev["rows"]
        names = list(dict.fromkeys(r["row_name"] for r in rows))
        dates = [r["date"] for r in rows]
        ev["event_name"] = names[0]
        ev["schedule_row_names"] = names
        ev["dates"] = dates
        ev["start_date"], ev["end_date"] = min(dates), max(dates)
        ev["locations"] = list(dict.fromkeys(r["location"] for r in rows if r["location"]))
        ev["home_away"] = rows[0]["home_away"]
        ev["schedule_results_by_day"] = [{"date": r["date"], "result": r["result"]} for r in rows]
        ev["schedule_game_ids"] = [r["game_id"] for r in rows]
        ev["recap_urls"] = list(dict.fromkeys(SITE + u if u.startswith("/") else u for r in rows for u in r["recaps"]))
        ev["recaps_by_day"] = [{"date": r["date"], "recap_urls": [SITE + u if u.startswith("/") else u for u in r["recaps"]]}
                               for r in rows]
        docs = []
        for r in rows:
            for href, label in r["docs"]:
                path = href if href.startswith("/") else re.sub(r"^https?://[^/]+", "", href)
                docs.append({
                    "label": label,
                    "schedule_row_date": r["date"],
                    "site_url": SITE + path,
                    "cdn_url": CDN + path,
                    "file_name": path.rsplit("/", 1)[1],
                })
        ev["result_documents"] = docs
        ev["slug"] = f"{ev['start_date']}-{slugify(ev['event_name'])}"
        ev["schedule_url"] = SEASONS[season]["schedule_url"]
        del ev["rows"]
    return events
