"""Official UC Davis women's golf result PDFs -> round-total JSON records (2021-22 and 2022-23).

Offline and deterministic. Paths are relative to the repository root. Reads
  data/raw/ucdavis/schedule/<season>.html       official schedule pages (saved copies)
  data/raw/ucdavis/results/<season>/*.pdf       official result PDFs, unchanged
  data/raw/ucdavis/downloads.json, recaps.json  download log and recap classification
  data/roster/                                  official rosters and the alias registry
and regenerates
  data/historical/round_totals/<season>/<slug>.json, inventory.json, inventory.md, report.md

Privacy rule: player-level data is written only for UC Davis players. Other schools appear only as team rows.
Other schools' player lines are parsed in memory solely so that every line is accounted for; their text is
never written anywhere. The run ends with a self-audit that fails (exit status 2) if any other school's player
name (first two name tokens of any non-UC Davis player row in the PDFs) appears in a generated file.

Run from the repository root:  uv run python -m asa_golf.historical.pdf_records
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pypdf

from ..ingest import load_aliases, load_roster
from . import schedule

logging.getLogger("pypdf").setLevel(logging.ERROR)

PARSER_VERSION = "1.1.0"
UCD = "UC Davis"
# Inputs and outputs, relative to the repository root. Generated files always refer to these paths, so the
# output is identical wherever it is written.
ROSTER_DIR = Path("data/roster")
PDF_DIR = Path("data/raw/ucdavis/results")
DOWNLOADS_FILE = Path("data/raw/ucdavis/downloads.json")
RECAPS_FILE = Path("data/raw/ucdavis/recaps.json")
OUTPUT_DIR = Path("data/historical/round_totals")
STATUS_TOKENS = {"-", "W", "WD", "D", "DQ", "A", "X", "NS", "DNS", "DNF", "NC", "RTD"}
COUNTING_SCORES = 4  # team score per round = best 4 player scores (5-player lineup)

POS_RE = re.compile(r"^(?:T-?\d+|\d+|-)$")
TOPAR_RE = re.compile(r"^(?:[+-]\d+|E|-)$")
THRU_RE = re.compile(r"^\((?:F|\d{1,2})\)$")
UCD_ONLY_LINE_RE = re.compile(r"^(?:[T\d\- ]+ )?(?:\*?[A-Za-z'.\-]+ ){0,5}\*? ?\(?UC Davis\)?(?: [\dA-Z+\-()E. ]+)?$")
UCD_SUFFIX_RE = re.compile(r"^(?P<name>.*?)\s*\b(?P<team>UC Davis(?: \([A-Z]\))?)$")

FORMAT_LABELS = {
    "gs_team_scores": "golfstat 'Team Scores' (positions after each round, round strokes, total, to-par)",
    "gs_player_leaderboard": "golfstat 'Start Finish Player Team Scores' individual leaderboard",
    "gs_team_player_breakdown": "golfstat 'Pos. Team/Player (seed) Rd 1..n Total' team blocks with seeded lineup",
    "gs_individuals": "golfstat 'Individuals' list (players entered as individuals)",
    "gs_top20_summary": "golfstat 'finish top 20 schools scores' summary page",
    "gs_statistics": "golfstat scoring statistics (par-3/4/5 averages, birdies...) - not parsed",
    "gs_course_statistics": "golfstat course statistics with hole par/yardage tables - course par/yards only",
    "bf_team_standings": "BirdieFire 'Pos. School Rnd 1..n Total To Par' team standings",
    "bf_team_breakdown": "BirdieFire team blocks (team line followed by its players)",
    "bf_individuals": "BirdieFire 'Pos. Name School' individuals list",
    "bf_top20_teams": "BirdieFire 'Top 20 Teams' summary",
    "bf_top20_players": "BirdieFire 'Top 20 Players' summary",
    "bf_leaderboard": "BirdieFire 'Final Round Results' leaderboard (Today, Thru, +/-, R1..Rn, Total)",
    "bf_statistics": "BirdieFire team/player statistics - not parsed",
    "bf_course_statistics": "BirdieFire course statistics - not parsed",
}
SKIPPED_SECTIONS = {"gs_statistics", "bf_statistics", "bf_course_statistics"}
WRAPPABLE_SECTIONS = {"bf_individuals", "bf_top20_players", "bf_leaderboard"}

HEADERS = [
    (re.compile(r"^((?:\d+ )+)Team Scores$"), "gs_team_scores"),
    (re.compile(r"^Start Finish Player Team Scores$"), "gs_player_leaderboard"),
    (re.compile(r"^Pos\. Team/Player \(seed\)((?: Rd \d+)+) Total$"), "gs_team_player_breakdown"),
    (re.compile(r"^Individuals$"), "gs_individuals"),
    (re.compile(r"^Pos\. Player \(Team\)((?: Rd \d+)+) Total$"), "gs_individuals"),
    (re.compile(r"^finish top 20 schools scores$"), "gs_top20_summary"),
    (re.compile(r"^finish top 20 players school scores$"), "gs_top20_summary"),
    (re.compile(r"^Par 3 Scoring$"), "gs_statistics"),
    (re.compile(r"^Average score per round$"), "gs_course_statistics"),
    (re.compile(r"^Pos\. School((?: Rnd \d+)+) Total To Par$"), "bf_team"),
    (re.compile(r"^Pos\. Name School((?: Rnd \d+)+) Total To Par$"), "bf_individuals"),
    (re.compile(r"^Pos\. Top 20 Teams((?: Rnd \d+)+) Total To Par$"), "bf_top20_teams"),
    (re.compile(r"^Pos\. Top 20 Players School((?: Rnd \d+)+) Total To Par$"), "bf_top20_players"),
    (re.compile(r"^Pos Name School Today Thru \+/-((?: R\d+)+) Total$"), "bf_leaderboard"),
    (re.compile(r"^Round \d+ (?:Team|Player) Statistics\b"), "bf_statistics"),
    (re.compile(r"^Course Statistics$"), "bf_course_statistics"),
]


def norm(raw: str) -> str:
    return re.sub(r"\s+", " ", raw.replace("\xa0", " ")).strip()


# --------------------------------------------------------------------------- PDF scanning


@dataclass
class Line:
    page: int
    idx: int
    text: str
    role: str = "content"
    section: str | None = None
    rounds_hint: int | None = None


@dataclass
class Row:
    section: str
    lines: list[Line]
    data: dict
    owner_team: str | None = None  # team block a player row belongs to (breakdown sections)

    @property
    def text(self) -> str:
        return " ".join(l.text for l in self.lines)

    @property
    def page(self) -> int:
        return self.lines[0].page

    def src(self) -> dict:
        return {"page": self.page, "line_index": [l.idx for l in self.lines], "section": self.section,
                "line": self.text}


@dataclass
class ParsedPdf:
    path: Path
    page_count: int
    chars_per_page: list[int]
    producer: str | None
    creator: str | None
    lines: list[Line] = field(default_factory=list)
    rows: list[Row] = field(default_factory=list)
    unparsed: list[Line] = field(default_factory=list)
    n_rounds: int | None = None
    header: dict = field(default_factory=dict)
    course_tables: dict = field(default_factory=dict)

    @property
    def text_extractable(self) -> bool:
        return self.page_count > 0 and all(c > 0 for c in self.chars_per_page)

    def sections(self) -> dict[str, list[int]]:
        out: dict[str, set] = defaultdict(set)
        for l in self.lines:
            if l.section and l.role not in ("blank", "boilerplate", "metadata"):
                out[l.section].add(l.page)
        return {k: sorted(v) for k, v in out.items()}

    def rows_in(self, section: str) -> list[Row]:
        return [r for r in self.rows if r.section == section]


def match_header(text: str) -> tuple[str, int | None] | None:
    for rx, kind in HEADERS:
        m = rx.match(text)
        if m:
            n = len(re.findall(r"\d+", m.group(1))) if m.groups() else None
            return kind, n
    return None


def is_score_tok(tok: str) -> bool:
    return tok.isdigit() or tok in STATUS_TOKENS


def trailing_run(tokens: list[str]) -> tuple[list[str], list[str]]:
    i = len(tokens)
    while i > 0 and is_score_tok(tokens[i - 1]):
        i -= 1
    return tokens[:i], tokens[i:]


def split_run(run: list[str], n: int, total_required: bool) -> tuple[list[str], str | None] | None:
    if len(run) == n + 1:
        return run[:n], run[n]
    if len(run) == n and not total_required:
        return run, None
    return None


def first_number(values: list[str]) -> int | None:
    return next((int(v) for v in values if v.isdigit()), None)


def p_gs_team_scores(t: str, n: int) -> dict | None:
    tok = t.split()
    if len(tok) < n + 3 or not TOPAR_RE.match(tok[-1]):
        return None
    head, run = trailing_run(tok[:-1])
    sr = split_run(run, n, total_required=n > 1)
    if not sr or len(head) < n + 1 or not all(POS_RE.match(x) for x in head[:n]):
        return None
    return {"type": "team", "school": " ".join(head[n:]), "position_text": head[n - 1],
            "positions_after_round_text": head[:n], "rounds_text": sr[0], "total_text": sr[1],
            "to_par_text": tok[-1]}


def p_gs_leaderboard(t: str, n: int) -> dict | None:
    all_tok = t.split()
    thru = [x for x in all_tok if THRU_RE.match(x)]
    tok = [x for x in all_tok if not THRU_RE.match(x)]
    if len(tok) < 5 or not TOPAR_RE.match(tok[-1]):
        return None
    head, run = trailing_run(tok[:-1])
    sr = split_run(run, n, total_required=n > 1)
    short = False
    if not sr and n > 1 and 2 <= len(run) <= n:
        # Fewer round scores than the event had (e.g. withdrew): round numbers cannot be aligned.
        sr, short = (run[:-1], run[-1]), True
    if not sr or len(head) < 3 or not (POS_RE.match(head[0]) and POS_RE.match(head[1])):
        return None
    out: dict[str, Any] = {"type": "player", "start_position_text": head[0], "position_text": head[1],
           "name_team": " ".join(head[2:]), "rounds_text": sr[0], "total_text": sr[1],
           "to_par_text": tok[-1], "thru_text": thru[0] if thru else None}
    if short:
        out["short_row"] = True
    return out


def p_gs_team_player(t: str, n: int) -> dict | None:
    tok = t.split()
    head, run = trailing_run(tok)
    if len(run) != n + 1 or len(head) < 2:
        return None
    pos = head[0] if POS_RE.match(head[0]) else None
    rest = head[1:] if pos else head
    if not rest:
        return None
    if re.match(r"^\(\d+\)$", rest[-1]):
        return {"type": "player", "position_text": pos, "name": " ".join(rest[:-1]), "seed_text": rest[-1][1:-1],
                "rounds_text": run[:n], "total_text": run[n]}
    return {"type": "team", "position_text": pos, "school": " ".join(rest), "rounds_text": run[:n],
            "total_text": run[n]}


def p_gs_individual(t: str, n: int) -> dict | None:
    tok = t.split()
    head, run = trailing_run(tok)
    if len(run) != n + 1 or len(head) < 3 or not POS_RE.match(head[0]):
        return None
    m = re.match(r"^(.*) \(([^()]+)\)$", " ".join(head[1:]))
    if not m:
        return None
    return {"type": "player", "position_text": head[0], "name": m.group(1), "team": m.group(2),
            "rounds_text": run[:n], "total_text": run[n]}


def p_gs_top20(t: str, n: int) -> dict | None:
    tok = t.split()
    if len(tok) < n + 3 or not TOPAR_RE.match(tok[-1]):
        return None
    head, run = trailing_run(tok[:-1])
    sr = split_run(run, n, total_required=n > 1)
    if not sr or len(head) < 2 or not POS_RE.match(head[0]):
        return None
    first = first_number(sr[0])
    if first is not None and first >= 150:
        return {"type": "team", "position_text": head[0], "school": " ".join(head[1:]), "rounds_text": sr[0],
                "total_text": sr[1], "to_par_text": tok[-1]}
    return {"type": "player", "position_text": head[0], "name_team": " ".join(head[1:]), "rounds_text": sr[0],
            "total_text": sr[1], "to_par_text": tok[-1]}


def p_bf_row(t: str, n: int) -> dict | None:
    tok = t.split()
    if len(tok) < n + 3 or not TOPAR_RE.match(tok[-1]):
        return None
    head, run = trailing_run(tok[:-1])
    if len(run) != n + 1 or not head:
        return None
    if len(head) >= 2 and head[0] == "T" and head[1].isdigit():
        pos, rest = f"T {head[1]}", head[2:]
    elif re.match(r"^T?\d+$", head[0]):
        pos, rest = head[0], head[1:]
    else:
        pos, rest = None, head
    if not rest:
        return None
    first = first_number(run[:n])
    kind = "team" if first is not None and first >= 150 else "player"
    key = "school" if kind == "team" else "name_team"
    return {"type": kind, "position_text": pos, key: " ".join(rest), "rounds_text": run[:n], "total_text": run[n],
            "to_par_text": tok[-1]}


def p_bf_leaderboard(t: str, n: int) -> dict | None:
    tok = t.split()
    if len(tok) < n + 6:
        return None
    total, rounds, to_par, thru, today = tok[-1], tok[-1 - n:-1], tok[-2 - n], tok[-3 - n], tok[-4 - n]
    def ok_topar(x: str) -> bool:
        return bool(TOPAR_RE.match(x)) or x in STATUS_TOKENS

    if not (is_score_tok(total) and all(is_score_tok(x) for x in rounds) and ok_topar(to_par)
            and (re.match(r"^(?:F|\d{1,2})$", thru) or thru in STATUS_TOKENS) and ok_topar(today)
            and (POS_RE.match(tok[0]) or tok[0] in STATUS_TOKENS)):
        return None
    middle = tok[1:-4 - n]
    if not middle:
        return None
    return {"type": "player", "position_text": tok[0], "name_team": " ".join(middle), "rounds_text": rounds,
            "total_text": total, "to_par_text": to_par, "today_to_par_text": today, "thru_text": thru}


ROW_PARSERS = {
    "gs_team_scores": p_gs_team_scores,
    "gs_player_leaderboard": p_gs_leaderboard,
    "gs_team_player_breakdown": p_gs_team_player,
    "gs_individuals": p_gs_individual,
    "gs_top20_summary": p_gs_top20,
    "bf_team_standings": p_bf_row,
    "bf_team_breakdown": p_bf_row,
    "bf_individuals": p_bf_row,
    "bf_top20_teams": p_bf_row,
    "bf_top20_players": p_bf_row,
    "bf_leaderboard": p_bf_leaderboard,
}


def extract_pdf(path: Path) -> tuple[ParsedPdf, list[list[str]]]:
    reader = pypdf.PdfReader(str(path))
    raw_pages = [(p.extract_text() or "").splitlines() for p in reader.pages]
    meta: dict[Any, Any] = reader.metadata or {}
    doc = ParsedPdf(path=path, page_count=len(reader.pages),
                    chars_per_page=[sum(len(norm(x)) for x in pg) for pg in raw_pages],
                    producer=str(meta.get("/Producer")) if meta.get("/Producer") else None,
                    creator=str(meta.get("/Creator")) if meta.get("/Creator") else None)
    return doc, raw_pages


def find_headers(doc: ParsedPdf, pages: list[list[str]]) -> set[str]:
    """Collect event header info and return the set of boilerplate line texts."""
    boiler = set()
    first = [norm(x) for x in pages[0]] if pages else []
    if len(first) > 3 and first[1].startswith("Hosted by"):
        doc.header = {"generator": "BirdieFire", "tournament_name": first[0], "host_line": first[1],
                      "dates_location_line": first[2], "course_line": first[3]}
        m = re.match(r"^(.*?)\s*\|\s*(.*)$", first[2])
        if m:
            doc.header["dates_text"], doc.header["location"] = m.group(1), m.group(2)
        if first[3].startswith("Course:"):
            doc.header["course"] = first[3].split(":", 1)[1].strip()
        boiler.update(first[:4])
        for pg in pages:
            for raw in pg:
                t = norm(raw)
                m = re.match(r"^Par-Yardage: (\d+)-(\d+)$", t)
                if m and "par_printed" not in doc.header:
                    doc.header.update({"par_yardage_line": t, "par_printed": int(m.group(1)),
                                       "yardage_printed": int(m.group(2))})
                if t.startswith("Final Round Results - ") and "final_round_line" not in doc.header:
                    doc.header["final_round_line"] = t
        return boiler
    for pg in pages:
        texts = [norm(x) for x in pg]
        for i, t in enumerate(texts):
            if t.startswith("Dates:"):
                prev = [x for x in texts[:i] if x][-4:]
                if len(prev) == 4 and not doc.header:
                    doc.header = {"generator": "Golfstat", "tournament_name": prev[0], "course": prev[1],
                                  "location": prev[2], "subtitle_line": prev[3],
                                  "dates_text": t.split(":", 1)[1].strip()}
                boiler.update(prev + [t])
        if doc.header:
            break
    return boiler


def scan(doc: ParsedPdf, pages: list[list[str]]) -> None:
    boiler = find_headers(doc, pages)
    birdiefire = doc.header.get("generator") == "BirdieFire"
    current, n_cur, seen_bf_team = None, None, False
    for pno, pg in enumerate(pages, 1):
        for idx, raw in enumerate(pg):
            t = norm(raw)
            line = Line(pno, idx, t, section=current, rounds_hint=n_cur)
            if not t:
                line.role = "blank"
            elif t in boiler or t == "GOLFSTAT COLLEGIATE SCORING SYSTEM" or t.startswith("Mark Laesch - COPYRIGHT"):
                line.role, line.section = "boilerplate", None
            elif birdiefire and idx <= 5 and t.isdigit():
                line.role, line.section = "boilerplate", None  # BirdieFire page number
            elif birdiefire and (t.startswith("Par-Yardage:") or t.startswith("Final Round Results - ")):
                line.role, line.section = "metadata", None
            else:
                h = match_header(t)
                if h:
                    kind, n = h
                    if kind == "bf_team":
                        kind = "bf_team_breakdown" if seen_bf_team else "bf_team_standings"
                        seen_bf_team = True
                    current = kind
                    n_cur = n if n is not None else n_cur
                    line.role, line.section, line.rounds_hint = "header", kind, n_cur
                elif current is None:
                    line.role = "outside_section"
            doc.lines.append(line)
    hints = [l.rounds_hint for l in doc.lines if l.role == "header" and l.rounds_hint]
    doc.n_rounds = Counter(hints).most_common(1)[0][0] if hints else None


def parse_rows(doc: ParsedPdf) -> None:
    n = doc.n_rounds or 3
    buffer: list[Line] = []
    owner_team = None

    def flush_buffer():
        doc.unparsed.extend(buffer)
        for b in buffer:
            b.role = "unparsed"
        buffer.clear()

    for line in doc.lines:
        sec = line.section
        if line.role != "content" or sec is None:
            if line.role == "header" or (line.role == "blank" and sec in ("bf_team_breakdown",)):
                flush_buffer()
            continue
        if sec in SKIPPED_SECTIONS:
            line.role = "skipped"
            continue
        if sec == "gs_course_statistics":
            line.role = "course_table"
            continue
        parser = ROW_PARSERS.get(sec)
        if parser is None:
            line.role = "unparsed"
            doc.unparsed.append(line)
            continue
        starts_row = bool(re.match(r"^(?:T ?\d+|\d+|WD|DQ|\*)\b", line.text))
        if buffer and (starts_row or buffer[0].section != sec):
            flush_buffer()
        if buffer and sec in WRAPPABLE_SECTIONS:
            joined = " ".join(b.text for b in buffer + [line])
            data = parser(joined, n)
            if data:
                rows_lines = buffer + [line]
                buffer.clear()
                for b in rows_lines:
                    b.role = "row"
                doc.rows.append(Row(sec, rows_lines, data))
                continue
            if len(buffer) >= 3:
                flush_buffer()
        data = parser(line.text, n)
        if data:
            flush_buffer()
            line.role = "row"
            row = Row(sec, [line], data)
            if sec in ("bf_team_breakdown", "gs_team_player_breakdown"):
                if data["type"] == "team":
                    owner_team = data["school"]
                else:
                    row.owner_team = owner_team
            doc.rows.append(row)
        elif sec in WRAPPABLE_SECTIONS and not trailing_run(line.text.split())[1]:
            buffer.append(line)  # fragment of a wrapped row (long school names wrap in BirdieFire PDFs)
        else:
            line.role = "unparsed"
            doc.unparsed.append(line)
    flush_buffer()


def parse_course_tables(doc: ParsedPdf) -> None:
    """Hole par/yardage tables printed in golfstat course statistics (course data, not scores)."""
    tables: dict[str, dict[int, tuple[int, int]]] = defaultdict(dict)
    title, kind = None, None
    for l in doc.lines:
        if l.section != "gs_course_statistics":
            continue
        if re.match(r"^(Round \d+|All rounds)$", l.text):
            title, kind = l.text, None
            continue
        if l.text.startswith("hole par yards"):
            kind = "distribution" if "double eagle" in l.text else "difficulty"
            continue
        m = re.match(r"^(\d{1,2}) ([3-6]) (\d{2,3})\b", l.text)
        if m and title and kind == "distribution":
            tables[title][int(m.group(1))] = (int(m.group(2)), int(m.group(3)))
    summary = {}
    for t, holes in tables.items():
        complete = sorted(holes) == list(range(1, 19))
        summary[t] = {"holes": len(holes), "complete_18": complete,
                      "par_sum": sum(p for p, _ in holes.values()) if complete else None,
                      "yards_sum": sum(y for _, y in holes.values()) if complete else None,
                      "pages": sorted({l.page for l in doc.lines if l.section == "gs_course_statistics"})}
    doc.course_tables = summary


def parse_pdf(path: Path) -> ParsedPdf:
    doc, pages = extract_pdf(path)
    if doc.text_extractable:
        scan(doc, pages)
        parse_rows(doc)
        parse_course_tables(doc)
    return doc


# --------------------------------------------------------------------------- normalisation helpers


def to_int(tok: str | None) -> int | None:
    return int(tok) if tok is not None and tok.isdigit() else None


def parse_pos(text: str | None) -> tuple[int | None, bool | None]:
    if not text or text == "-":
        return None, None
    m = re.match(r"^(T)?\s?-?(\d+)$", text)
    return (int(m.group(2)), bool(m.group(1))) if m else (None, None)


def to_par_value(text: str | None) -> int | None:
    if text is None or text == "-":
        return None
    return 0 if text == "E" else int(text)


def rounds_values(rounds_text: list[str], zero_is_missing: bool = False) -> tuple[list, list]:
    vals: list[int | None] = []
    marks: list[str | None] = []
    for tok in rounds_text:
        if tok.isdigit() and not (zero_is_missing and tok == "0"):
            vals.append(int(tok))
            marks.append(None)
        else:
            vals.append(None)
            marks.append(tok if tok != "0" else "0 (printed zero; treated as no score)")
    return vals, marks


@dataclass(frozen=True)
class Identities:
    """UC Davis player names per season: the official roster names and every alias in the shared registry."""

    names: dict[str, dict[str, tuple[str, str]]]  # season -> printed name -> (canonical name, match basis)

    @classmethod
    def load(cls, root: Path, seasons: Iterable[str]) -> Identities:
        registry = load_aliases(root / ROSTER_DIR / "aliases.json")
        names: dict[str, dict[str, tuple[str, str]]] = {}
        for season in seasons:
            roster = load_roster(root / ROSTER_DIR / f"ucdavis_womens_golf_{season}.json", registry)
            known: dict[str, tuple[str, str]] = {p.full_name: (p.full_name, "exact_roster_match") for p in roster.players}
            for p in roster.players:
                for alias in p.clippd_names:  # registry aliases and the printed official name
                    known.setdefault(alias, (p.full_name, "confirmed_alias"))
            names[season] = known
        return cls(names)

    def canonical_name(self, name: str, season: str) -> tuple[str | None, str]:
        canonical, basis = self.names[season].get(name, (None, "not_on_season_roster_manual_review"))
        return canonical, basis


def split_ucd(name_team: str) -> tuple[str, str] | None:
    m = UCD_SUFFIX_RE.match(name_team)
    if not m or not m.group("name"):
        return None
    return m.group("name"), m.group("team")


def clean_player_name(printed: str) -> tuple[str, str | None]:
    s = printed.strip()
    marker = None
    if s.endswith("*"):
        marker, s = "*", s[:-1].strip()
    if s.startswith("*"):
        marker, s = "*", s[1:].strip()
    return s, marker


def implied_par(total: int | None, tp: int | None, n_played: int) -> float | None:
    if total is None or tp is None or n_played == 0:
        return None
    return (total - tp) / n_played


# --------------------------------------------------------------------------- record building


def team_row_record(row: Row, n: int) -> dict:
    d = row.data
    pos, tied = parse_pos(d.get("position_text"))
    vals, marks = rounds_values(d["rounds_text"])
    total = to_int(d.get("total_text"))
    tp = to_par_value(d.get("to_par_text"))
    played = [v for v in vals if v is not None]
    rec = {
        "school": d["school"],
        "is_uc_davis": d["school"].startswith(UCD),
        "recorded": {
            "position_text": d.get("position_text"),
            "position": pos,
            "tie_marker_printed": tied,
            "positions_after_round_text": d.get("positions_after_round_text"),
            "rounds": vals,
            "round_marks": marks if any(marks) else None,
            "total": total,
            "to_par": d.get("to_par_text"),
        },
        "position": pos,
        "tied": True if tied else None,
        "position_basis": "recorded" if pos is not None else None,
        "tied_basis": "recorded ('T' printed)" if tied else None,
        "derived": {
            "rounds_sum": sum(played) if len(played) == len(vals) else None,
            "to_par_value": tp,
            "total_if_not_printed": sum(played) if total is None and len(played) == len(vals) else None,
            "implied_team_par_per_round": implied_par(total if total is not None else sum(played), tp, len(played)),
        },
        "source": row.src(),
    }
    return rec


def resolve_team_ties(teams: list[dict]) -> None:
    """Fill blank positions (BirdieFire prints a tie group's position once) and tie flags."""
    prev = None
    for t in teams:
        if t["position"] is None and prev is not None and t["recorded"]["total"] == prev["recorded"]["total"]:
            t["position"] = prev["position"]
            t["position_basis"] = "derived: position blank in PDF; same total as the row above (tie group)"
        prev = t
    by_total = defaultdict(list)
    for t in teams:
        if t["recorded"]["total"] is not None:
            by_total[(t["position"], t["recorded"]["total"])].append(t)
    for group in by_total.values():
        if len(group) > 1:
            for t in group:
                if t["tied"] is not True:
                    t["tied"] = True
                    t["tied_basis"] = ("derived: same position and total as another team; PDF prints the first "
                                       "row of a tie group without 'T' (or leaves it blank)")
    for t in teams:
        if t["tied"] is None and t["position"] is not None:
            t["tied"] = False
            t["tied_basis"] = "derived: no 'T' prefix and no other team with the same total"


def team_of(name_team: str, schools: list[str]) -> str | None:
    """School of a combined 'Player Name School' string = longest known school name it ends with."""
    hits = [s for s in schools if name_team.endswith(" " + s)]
    return max(hits, key=len) if hits else None


def team_rounds_match_player_rows(doc: ParsedPdf, school: str, team_rounds: list, n: int,
                                  schools: list[str]) -> bool | None:
    """In-memory check for a non-UC Davis team: do its round strokes equal the best-4 sum of its own printed
    player rows? Only the boolean is written; no player-level data leaves this function."""
    if schools.count(school) > 1:
        return None  # two teams print the same school name; rows cannot be attributed
    rows = [r for r in doc.rows_in("gs_player_leaderboard") + doc.rows_in("bf_leaderboard")
            if r.data["type"] == "player" and team_of(r.data["name_team"], schools) == school
            and not r.data["name_team"][: -len(school)].strip().endswith("*")
            and not r.data["name_team"].startswith("*")]
    if not rows:
        rows = [r for r in doc.rows_in("bf_team_breakdown") + doc.rows_in("gs_team_player_breakdown")
                if r.data["type"] == "player" and r.owner_team == school]
    if len(rows) < COUNTING_SCORES:
        return None
    for i in range(n):
        vals = sorted(int(r.data["rounds_text"][i]) for r in rows
                      if i < len(r.data["rounds_text"]) and r.data["rounds_text"][i].isdigit()
                      and not r.data.get("short_row"))
        if len(vals) < COUNTING_SCORES or team_rounds[i] is None or sum(vals[:COUNTING_SCORES]) != team_rounds[i]:
            return False
    return True


def player_record(row: Row, season: str, n: int, identities: Identities) -> dict:
    d = row.data
    if "name" in d:
        name_printed = d["name"]
    elif row.section == "bf_team_breakdown":  # player lines inside a team block carry no school name
        name_printed = d["name_team"]
    else:
        ucd = split_ucd(d["name_team"])
        if ucd is None:
            raise ValueError(f"page {row.page}: not a UC Davis player row")
        name_printed = ucd[0]
    name, marker = clean_player_name(name_printed)
    canon, basis = identities.canonical_name(name, season)
    pos, tied = parse_pos(d.get("position_text"))
    zero_missing = row.section in ("gs_team_player_breakdown", "gs_individuals")
    vals, marks = rounds_values(d["rounds_text"], zero_is_missing=zero_missing)
    if d.get("short_row"):
        vals, marks = [None] * n, [f"unaligned: only {len(d['rounds_text'])} round score(s) printed "
                                   f"({' '.join(d['rounds_text'])})"] * n
    total = to_int(d.get("total_text"))
    tp = to_par_value(d.get("to_par_text"))
    played = [v for v in vals if v is not None]
    recorded = {
        "position_text": d.get("position_text"),
        "position": pos,
        "tie_marker_printed": tied,
        "rounds": vals,
        "round_marks": marks if any(marks) else None,
        "total": total,
        "to_par": d.get("to_par_text"),
    }
    for k in ("start_position_text", "thru_text", "today_to_par_text", "seed_text"):
        if d.get(k) is not None:
            recorded[k] = d[k]
    rec = {
        "name_as_printed": name_printed,
        "name": name,
        "canonical_name": canon,
        "name_match": basis,
        "individual_marker": marker,
        "recorded": recorded,
        "derived": {
            "rounds_played": len(played),
            "rounds_sum": sum(played) if played else None,
            "to_par_value": tp,
            "total_if_not_printed": sum(played) if total is None and played and len(played) == len(vals) else None,
            "implied_par_per_round": implied_par(total if total is not None else (sum(played) if played else None),
                                                 tp, len(played)),
        },
        "source": row.src(),
    }
    missing = [i + 1 for i, v in enumerate(vals) if v is None]
    if missing:
        rec["missing_rounds"] = [{"round": r, "printed": d["rounds_text"][r - 1]} for r in missing]
    return rec


PERSON_NAME_RE = re.compile(r"^\*?[A-Za-z][A-Za-z'.\-]*(?: [A-Za-z][A-Za-z'.\-]*){1,5}(?: ?\*)?$")


def plausible_person_name(row: Row) -> bool:
    """Guard against merged/garbled lines: a UC Davis name must look like a single person's name."""
    d = row.data
    if "name" in d:
        name = d["name"]
    elif row.section == "bf_team_breakdown":
        name = d["name_team"]
    else:
        split = split_ucd(d.get("name_team", ""))
        name = split[0] if split else ""
    return len(row.lines) == 1 and bool(PERSON_NAME_RE.match(name))


def ucd_player_rows(doc: ParsedPdf, section: str) -> list[Row]:
    out = []
    for r in doc.rows_in(section):
        d = r.data
        if d["type"] != "player":
            continue
        if section in ("bf_team_breakdown", "gs_team_player_breakdown"):
            if (r.owner_team or "").startswith(UCD):
                out.append(r)
        elif section == "gs_individuals":
            if d["team"].startswith(UCD):
                out.append(r)
        elif split_ucd(d.get("name_team", "")):
            out.append(r)
    return out


def team_rows(doc: ParsedPdf, section: str) -> list[Row]:
    return [r for r in doc.rows_in(section) if r.data["type"] == "team"]


def compare_values(a: dict, b: dict, keys=("rounds", "total", "position")) -> list[str]:
    diffs = []
    for k in keys:
        va, vb = a.get(k), b.get(k)
        if va is None or vb is None:
            continue
        if va != vb:
            diffs.append(f"{k}: {va} vs {vb}")
    return diffs


def parse_schedule_result(text: str | None) -> dict | None:
    if not text:
        return None
    m = re.match(r"^(t-?|T-?)?(\d+)(?:st|nd|rd|th)? of (\d+)$", text.strip())
    if not m:
        return None
    return {"text": text, "position": int(m.group(2)), "tied": bool(m.group(1)), "field_size": int(m.group(3))}


def build_record(season: str, ev: dict, doc_meta: dict, doc: ParsedPdf, recaps: dict,
                 identities: Identities) -> dict:
    if doc.n_rounds is None:
        raise ValueError(f"{doc.path.name}: the number of rounds could not be determined")
    n = doc.n_rounds
    reasons: list[dict] = []

    def reason(code: str, severity: str, detail: str):
        reasons.append({"code": code, "severity": severity, "detail": detail})

    sections = doc.sections()
    team_primary_section = next((s for s in ("gs_team_scores", "bf_team_standings", "gs_team_player_breakdown")
                                 if team_rows(doc, s)), None)
    player_primary_section = next((s for s in ("gs_player_leaderboard", "bf_leaderboard")
                                   if s in sections), None)

    # ---- teams
    teams = [team_row_record(r, n) for r in team_rows(doc, team_primary_section)] if team_primary_section else []
    resolve_team_ties(teams)
    if not teams:
        reason("no_team_rows", "data", "no team standings rows could be parsed")
    dup = Counter(t["school"] for t in teams)
    for school, cnt in dup.items():
        if cnt > 1:
            where = ", ".join(f"position {t['recorded']['position_text']} (page {t['source']['page']})"
                              for t in teams if t["school"] == school)
            reason("duplicate_team_name", "identity",
                   f"{cnt} team rows are printed as '{school}' ({where}); the PDF does not distinguish them "
                   f"(possibly A/B teams) - team-level only")
    ucd_team = next((t for t in teams if t["is_uc_davis"]), None)
    if teams and not ucd_team:
        reason("uc_davis_team_missing", "data", "UC Davis team row not found in team standings")

    # ---- UC Davis players (primary leaderboard) and secondary sources
    suspect_rows = [r for s in doc.sections() for r in ucd_player_rows(doc, s) if not plausible_person_name(r)]
    for r in suspect_rows:
        reason("unparsed_uc_davis_line", "data", f"page {r.page} ({r.section}): UC Davis row could not be "
                                                 f"isolated cleanly; text withheld - check the PDF manually")
    doc.rows = [r for r in doc.rows if r not in suspect_rows]
    players = [player_record(r, season, n, identities) for r in ucd_player_rows(doc, player_primary_section)] \
        if player_primary_section else []
    if not players:
        reason("no_uc_davis_players", "data", "no UC Davis player rows parsed from the leaderboard")
    secondary_sections = [s for s in ("gs_team_player_breakdown", "gs_individuals", "gs_top20_summary",
                                      "bf_team_breakdown", "bf_individuals", "bf_top20_players") if s in sections]
    secondary = {s: [player_record(r, season, n, identities) for r in ucd_player_rows(doc, s)] for s in secondary_sections}

    cross_checks = []
    by_name = {p["name"]: p for p in players}
    for s, recs in secondary.items():
        for sp in recs:
            pp = by_name.get(sp["name"])
            if pp is None:
                cross_checks.append({"section": s, "player": sp["name"], "result": "fail",
                                     "detail": "UC Davis player in this section not found in primary leaderboard",
                                     "source": sp["source"]})
                continue
            a = {"rounds": pp["recorded"]["rounds"], "total": pp["recorded"]["total"],
                 "position": pp["recorded"]["position"]}
            b = {"rounds": sp["recorded"]["rounds"], "total": sp["recorded"]["total"],
                 "position": sp["recorded"]["position"]}
            diffs = compare_values(a, b)
            if sp["recorded"].get("to_par") and pp["recorded"].get("to_par") and \
                    to_par_value(sp["recorded"]["to_par"]) != to_par_value(pp["recorded"]["to_par"]):
                diffs.append(f"to_par: {pp['recorded']['to_par']} vs {sp['recorded']['to_par']}")
            cross_checks.append({"section": s, "player": sp["name"], "result": "fail" if diffs else "pass",
                                 "detail": "; ".join(diffs) if diffs else "rounds/total/position agree",
                                 "source": sp["source"]})
            if s in ("gs_team_player_breakdown",) and sp["recorded"].get("seed_text"):
                pp["recorded_elsewhere"] = pp.get("recorded_elsewhere", []) + [
                    {"field": "lineup_seed", "value": sp["recorded"]["seed_text"], "source": sp["source"]}]
    teams_by_school = defaultdict(list)
    for t in teams:
        teams_by_school[t["school"]].append(t)
    for team_section in ("gs_team_player_breakdown", "gs_top20_summary", "bf_team_breakdown", "bf_top20_teams"):
        if team_section == team_primary_section or team_section not in sections:
            continue
        for r in team_rows(doc, team_section):
            st = team_row_record(r, n)
            cands = teams_by_school.get(st["school"], [])
            pt = next((c for c in cands if c["recorded"]["total"] == st["recorded"]["total"]),
                      cands[0] if cands else None)
            if pt is None:
                cross_checks.append({"section": team_section, "team": st["school"], "result": "fail",
                                     "detail": "team in this section not found in primary team standings",
                                     "source": st["source"]})
                continue
            diffs = compare_values(
                {"rounds": pt["recorded"]["rounds"], "total": pt["recorded"]["total"], "position": pt["position"]},
                {"rounds": st["recorded"]["rounds"], "total": st["recorded"]["total"],
                 "position": st["recorded"]["position"]})
            if st["recorded"]["to_par"] and pt["recorded"]["to_par"] and \
                    to_par_value(st["recorded"]["to_par"]) != to_par_value(pt["recorded"]["to_par"]):
                diffs.append(f"to_par: {pt['recorded']['to_par']} vs {st['recorded']['to_par']}")
            if pt["recorded"]["to_par"] is None and st["recorded"]["to_par"]:
                pt.setdefault("recorded_elsewhere", []).append(
                    {"field": "to_par", "value": st["recorded"]["to_par"], "source": st["source"]})
            cross_checks.append({"section": team_section, "team": st["school"], "result": "fail" if diffs else "pass",
                                 "detail": "; ".join(diffs) if diffs else "rounds/total/position agree",
                                 "source": st["source"]})
    for c in cross_checks:
        if c["result"] == "fail":
            reason("cross_section_mismatch", "data", f"{c['section']}: {c.get('player') or c.get('team')}: "
                                                     f"{c['detail']}")

    # ---- entry type (lineup vs individual)
    lineup_source = None
    lineup_names: set[str] = set()
    indiv_names: set[str] = set()
    if "gs_team_player_breakdown" in secondary:
        lineup_source = "gs_team_player_breakdown"
        lineup_names = {p["name"] for p in secondary["gs_team_player_breakdown"]}
    elif "bf_team_breakdown" in secondary:
        lineup_source = "bf_team_breakdown"
        lineup_names = {p["name"] for p in secondary["bf_team_breakdown"]}
    for s in ("gs_individuals", "bf_individuals"):
        indiv_names |= {p["name"] for p in secondary.get(s, [])}
    for p in players:
        evidence = []
        if p["individual_marker"] == "*":
            evidence.append("'*' marker on the leaderboard line (individual entry)")
        if p["name"] in indiv_names:
            evidence.append("listed in the PDF's individuals section")
        in_lineup = p["name"] in lineup_names
        if in_lineup:
            evidence.append(f"listed under the UC Davis team block ({lineup_source})")
        is_indiv = p["individual_marker"] == "*" or p["name"] in indiv_names
        if is_indiv and in_lineup:
            p["entry_type"] = None
            reason("entry_type_conflict", "data", f"{p['name']}: marked individual and listed in team lineup")
        elif is_indiv:
            p["entry_type"] = "individual"
        elif lineup_source:
            p["entry_type"] = "team_lineup" if in_lineup else None
            if not in_lineup:
                reason("entry_type_unknown", "data", f"{p['name']}: not in team block and not marked individual")
        else:
            p["entry_type"] = "team_lineup"
            evidence.append("no individual marker on leaderboard (PDF has no separate team-block/individuals "
                            "section to confirm)")
        p["entry_type_evidence"] = evidence
        if p["canonical_name"] is None:
            reason("uc_davis_name_not_on_roster", "identity",
                   f"'{p['name_as_printed']}' (page {p['source']['page']}) is not on the {season} roster and is "
                   f"not a confirmed alias; canonical_name left null")
        if p.get("missing_rounds"):
            reason("uc_davis_missing_round", "data",
                   f"{p['name']}: rounds {[m['round'] for m in p['missing_rounds']]} not numeric "
                   f"(printed {[m['printed'] for m in p['missing_rounds']]})")

    # ---- validation: row arithmetic
    row_checks = []

    def arith(kind: str, label: str, rec: dict):
        vals = rec["recorded"]["rounds"]
        total = rec["recorded"]["total"]
        if total is None:
            res, det = "not_applicable", "total not printed (single-round results)" if n == 1 else "total not printed"
        elif any(v is None for v in vals):
            res, det = "not_applicable", "one or more rounds missing"
        else:
            ok = sum(vals) == total
            res, det = ("pass" if ok else "fail"), f"{'+'.join(map(str, vals))}={sum(vals)} vs total {total}"
        tp = None
        if res == "fail" and rec["recorded"].get("to_par") not in (None, "-"):
            tp = to_par_value(rec["recorded"]["to_par"])
        if tp is not None:
            det += (f"; printed total and to-par imply par/round {(total - tp) / n:g}, rounds sum and to-par imply "
                    f"{(sum(vals) - tp) / n:g}")
        if res == "fail" and kind == "team":
            ok = team_rounds_match_player_rows(doc, label, vals, n, [t["school"] for t in teams])
            if ok is not None:
                det += ("; the team's round strokes equal the best-4 sum of its own player rows in every round, so "
                        "the printed total is the inconsistent value" if ok else
                        "; the team's round strokes do not match the best-4 sum of its player rows either")
        row_checks.append({"row": kind, "subject": label, "check": "rounds_sum_equals_total", "result": res,
                           "detail": det})
        if res == "fail":
            who = "UC Davis" if label.startswith(UCD) else "non-UC Davis"
            reason("rounds_sum_mismatch", "data", f"{kind} {label} ({who}): {det} - discrepancy is in the source PDF")

    for t in teams:
        arith("team", t["school"], t)
    for p in players:
        arith("uc_davis_player", p["name"], p)

    # ---- validation: implied par consistency
    team_pars = {t["school"]: t["derived"]["implied_team_par_per_round"] for t in teams
                 if t["derived"]["implied_team_par_per_round"] is not None}
    player_pars = {p["name"]: p["derived"]["implied_par_per_round"] for p in players
                   if p["derived"]["implied_par_per_round"] is not None}
    team_par_values = Counter(team_pars.values())
    player_par_values = Counter(player_pars.values())
    par_block: dict = {"printed_in_pdf": None, "derived_per_player_round": None, "derived_per_team_round": None}
    if doc.header.get("par_printed") is not None:
        par_block["printed_in_pdf"] = {"value": doc.header["par_printed"], "label": "OFFICIAL (printed in PDF)",
                                       "source_line": doc.header.get("par_yardage_line")}
    if team_par_values:
        tv, _ = team_par_values.most_common(1)[0]
        par_block["derived_per_team_round"] = {"value": tv, "label": "DERIVED",
                                               "basis": "(team total - team to-par) / rounds",
                                               "rows_consistent": len(team_par_values) == 1,
                                               "distinct_values": sorted(team_par_values)}
        for school, v in team_pars.items():
            if v != tv:
                reason("team_to_par_inconsistent", "data", f"team {school}: implied par/round {v} vs {tv}")
    elif teams:
        par_block["derived_per_team_round"] = {"value": None, "label": "DERIVED",
                                               "basis": "team to-par not printed in the team section used"}
    if player_par_values:
        pv, _ = player_par_values.most_common(1)[0]
        par_block["derived_per_player_round"] = {"value": pv, "label": "DERIVED",
                                                 "basis": "(player total - player to-par) / rounds played, "
                                                          "UC Davis rows only",
                                                 "rows_consistent": len(player_par_values) == 1,
                                                 "distinct_values": sorted(player_par_values)}
        for name, v in player_pars.items():
            if v != pv:
                reason("player_to_par_inconsistent", "data", f"player {name}: implied par/round {v} vs {pv}")
    tpv = par_block["derived_per_team_round"]["value"] if par_block["derived_per_team_round"] else None
    ppv = par_block["derived_per_player_round"]["value"] if par_block["derived_per_player_round"] else None
    if tpv is not None and ppv is not None:
        ok = tpv == COUNTING_SCORES * ppv
        par_block["team_vs_player_consistent"] = ok
        if not ok:
            reason("team_player_par_inconsistent", "data", f"team par/round {tpv} != 4 x player par/round {ppv}")
    if par_block["printed_in_pdf"] and ppv is not None and ppv != par_block["printed_in_pdf"]["value"]:
        reason("printed_par_mismatch", "data",
               f"printed par {par_block['printed_in_pdf']['value']} != implied par {ppv}")
    hole_tables = doc.course_tables
    use = hole_tables.get("All rounds") or next(iter(hole_tables.values()), None)
    if use and use.get("complete_18"):
        par_block["from_printed_hole_table"] = {
            "par": use["par_sum"], "yards": use["yards_sum"], "label": "DERIVED (sum of printed hole pars/yards)",
            "tables": hole_tables}
        if ppv is not None and use["par_sum"] != ppv:
            reason("hole_table_par_mismatch", "data", f"hole-table par {use['par_sum']} != implied par {ppv}")
    par_block["par_label"] = "OFFICIAL (printed in PDF)" if par_block["printed_in_pdf"] else "DERIVED"
    event_par = par_block["printed_in_pdf"]["value"] if par_block["printed_in_pdf"] else ppv
    event_yards = doc.header.get("yardage_printed") or (par_block.get("from_printed_hole_table") or {}).get("yards")
    statements = {}
    for u in ev["recap_urls"]:
        t = recaps.get(u, {}).get("par_yardage_text")
        m = re.match(r"^Par\s+(\d+)\D+?([\d,]+)\s*Yards$", t or "", re.I)
        if m and t not in statements:
            statements[t] = {"text": t, "first_seen_in": u, "par": int(m.group(1)),
                             "yards": int(m.group(2).replace(",", ""))}
    if statements:
        notes = []
        for st in statements.values():
            if event_par is not None and st["par"] != event_par:
                notes.append(f"recap par {st['par']} differs from PDF par {event_par:g}")
            if event_yards and st["yards"] != event_yards:
                notes.append(f"recap yardage {st['yards']} differs from PDF yardage {event_yards}")
        par_block["recap_cross_reference"] = {
            "label": "informational only - 'Par .. Yards' line stated in UC Davis recap text; not used for any value",
            "statements": list(statements.values()), "notes": notes,
            "par_agrees": all(st["par"] == event_par for st in statements.values()) if event_par else None}
    for p in players:
        p["derived"]["to_par_consistent_with_event_par"] = (
            None if p["derived"]["implied_par_per_round"] is None or ppv is None
            else p["derived"]["implied_par_per_round"] == ppv)
    for t in teams:
        t["derived"]["to_par_consistent_with_event_par"] = (
            None if t["derived"]["implied_team_par_per_round"] is None or tpv is None
            else t["derived"]["implied_team_par_per_round"] == tpv)

    # ---- validation: UC Davis best-4
    lineup = [p for p in players if p.get("entry_type") == "team_lineup"]
    best4: dict = {"lineup_players": [p["name"] for p in lineup], "lineup_source": lineup_source or
                   "leaderboard rows without individual marker", "rounds": []}
    if not ucd_team:
        best4.update({"result": "cannot_verify", "reason": "UC Davis team row not found"})
    elif len(lineup) != 5:
        best4.update({"result": "cannot_verify",
                      "reason": f"{len(lineup)} UC Davis lineup players identified (check requires exactly 5)"})
        if len(lineup) == 4:
            info = []
            for rnd in range(n):
                sc = [p["recorded"]["rounds"][rnd] for p in lineup]
                if all(v is not None for v in sc):
                    info.append({"round": rnd + 1, "sum_of_all_4": sum(sc), "team": ucd_team["recorded"]["rounds"][rnd],
                                 "equal": sum(sc) == ucd_team["recorded"]["rounds"][rnd]})
            best4["informational_sum_of_4"] = info
    else:
        results = []
        for rnd in range(n):
            sc = [p["recorded"]["rounds"][rnd] for p in lineup]
            avail = sorted(v for v in sc if v is not None)
            team_r = ucd_team["recorded"]["rounds"][rnd]
            if len(avail) < COUNTING_SCORES or team_r is None:
                results.append({"round": rnd + 1, "result": "cannot_verify", "scores": sc, "team": team_r,
                                "reason": "fewer than 4 numeric lineup scores or team round missing"})
                continue
            best = sum(avail[:COUNTING_SCORES])
            results.append({"round": rnd + 1, "result": "pass" if best == team_r else "fail", "scores": sc,
                            "best_4_sum": best, "team": team_r})
        best4["rounds"] = results
        res = {x["result"] for x in results}
        best4["result"] = "fail" if "fail" in res else ("cannot_verify" if "cannot_verify" in res else "pass")
        if best4["result"] == "fail":
            reason("best4_mismatch", "data", "; ".join(f"R{x['round']}: best4 {x.get('best_4_sum')} vs team "
                                                       f"{x['team']}" for x in results if x["result"] == "fail"))
    if best4["result"] == "cannot_verify":
        reason("best4_cannot_verify", "verification-gap", best4.get("reason") or "see validation.uc_davis_best4")

    # ---- validation: schedule consistency
    sched = parse_schedule_result(ev["schedule_results_by_day"][-1]["result"])
    sched_check = {"schedule_final_day_result": ev["schedule_results_by_day"][-1]["result"]}
    if sched and ucd_team:
        diffs = []
        if sched["position"] != ucd_team["position"]:
            diffs.append(f"position schedule {sched['position']} vs PDF {ucd_team['position']}")
        if sched["tied"] != bool(ucd_team["tied"]):
            diffs.append(f"tied schedule {sched['tied']} vs PDF {ucd_team['tied']}")
        if sched["field_size"] != len(teams):
            diffs.append(f"field size schedule {sched['field_size']} vs PDF team rows {len(teams)}")
        sched_check.update({"result": "fail" if diffs else "pass", "detail": "; ".join(diffs) or
                            "UC Davis position, tie flag and number of teams agree"})
        if diffs:
            reason("schedule_result_mismatch", "data", "; ".join(diffs))
    else:
        sched_check.update({"result": "cannot_verify", "detail": "schedule result text not parseable or no UC "
                                                                 "Davis team row"})

    # ---- completeness: rounds printed vs scheduled days
    days = len(ev["dates"])
    rounds_check: dict[str, Any] = {"rounds_in_pdf": n, "scheduled_days": days}
    if n is not None and n < days:
        ctx = sorted({k for u in ev["recap_urls"] for k in recaps.get(u, {}).get(
            "mentions_shortened_or_suspended_play", []) or []})
        rounds_check.update({"result": "fail", "recap_keywords": ctx})
        reason("fewer_rounds_than_scheduled_days", "completeness",
               f"PDF has {n} round(s) but the schedule lists {days} days ({', '.join(ev['dates'])}); "
               + (f"recap mentions {ctx} - confirm the event was shortened" if ctx else
                  "confirm whether the event was shortened or the PDF is partial"))
    else:
        rounds_check["result"] = "pass"

    # ---- line accounting / unparsed lines
    role_counts = Counter(l.role for l in doc.lines)
    unparsed = []
    for l in doc.unparsed:
        is_ucd = UCD in l.text
        clean_ucd = is_ucd and bool(UCD_ONLY_LINE_RE.match(l.text))
        unparsed.append({"page": l.page, "line_index": l.idx, "section": l.section,
                         "uc_davis_line": is_ucd,
                         "text": l.text if clean_ucd else ("[UC Davis line mixed with other content; text withheld]"
                                                           if is_ucd else "[non-UC Davis line; text withheld]")})
        if is_ucd:
            reason("unparsed_uc_davis_line", "data", f"page {l.page} line {l.idx}: "
                                                     f"{unparsed[-1]['text']}")
    if any(not u["uc_davis_line"] for u in unparsed):
        reason("unparsed_non_uc_davis_lines", "data",
               f"{sum(not u['uc_davis_line'] for u in unparsed)} non-UC Davis line(s) could not be parsed "
               f"(text withheld); team-level data may be affected")
    ucd_lines = [l for l in doc.lines if UCD in l.text]
    ucd_unaccounted = [l for l in ucd_lines if l.role not in ("row", "skipped", "course_table", "boilerplate")]

    record = {
        "schema_version": "1.0",
        "parser": {"name": "asa_golf.historical.pdf_records", "version": PARSER_VERSION, "pypdf_version": pypdf.__version__,
                   "text_normalisation": "pypdf extract_text(); NBSP->space; whitespace collapsed; trimmed"},
        "season": season,
        "slug": ev["slug"],
        "event": {
            "schedule": {
                "label": "recorded from the official schedule page",
                "event_name": ev["event_name"],
                "tournament_group_header": ev["tournament_header"],
                "dates": ev["dates"],
                "start_date": ev["start_date"],
                "end_date": ev["end_date"],
                "location": ev["locations"][0] if ev["locations"] else None,
                "home_away": ev["home_away"],
                "results_by_day": ev["schedule_results_by_day"],
            },
            "pdf_header": {"label": "recorded from the PDF", **doc.header},
            "derived": {"rounds": n, "teams_in_field": len(teams), "uc_davis_players": len(players)},
        },
        "provenance": {
            "schedule_url": ev["schedule_url"],
            "schedule_game_ids": ev["schedule_game_ids"],
            "recap_urls": ev["recap_urls"],
            "pdf_link_source": doc_meta["link_source"],
            "pdf_link_label": doc_meta["label"],
            "site_pdf_url": doc_meta["site_url"],
            "cdn_pdf_url": doc_meta["cdn_url"],
            "local_pdf": doc_meta["local_pdf"],
            "sha256": doc_meta["sha256"],
            "fetched_at_utc": doc_meta.get("fetched_at_utc"),
            "page_count": doc.page_count,
            "sections": {k: {"pages": v, "description": FORMAT_LABELS.get(k, k)} for k, v in sections.items()},
            "team_rows_from": team_primary_section,
            "uc_davis_players_from": player_primary_section,
            "secondary_sections_checked": secondary_sections + [s for s in ("bf_top20_teams",) if s in sections],
        },
        "teams": teams,
        "uc_davis_players": players,
        "validation": {
            "row_arithmetic": row_checks,
            "par": par_block,
            "uc_davis_best4": best4,
            "cross_section": cross_checks,
            "schedule_consistency": sched_check,
            "rounds_vs_schedule": rounds_check,
            "line_accounting": {
                "lines_total": len(doc.lines),
                "by_role": dict(sorted(role_counts.items())),
                "unparsed_lines": unparsed,
                "uc_davis_lines_total": len(ucd_lines),
                "uc_davis_lines_unaccounted": [{"page": l.page, "line_index": l.idx, "role": l.role,
                                                "text": l.text} for l in ucd_unaccounted],
            },
        },
    }
    if ucd_unaccounted:
        reason("uc_davis_line_unaccounted", "data", f"{len(ucd_unaccounted)} UC Davis line(s) outside parsed "
                                                    f"sections")
    # de-duplicate reasons, keep order
    seen, uniq = set(), []
    for item in reasons:
        key = (item["code"], item["detail"])
        if key not in seen:
            seen.add(key)
            uniq.append(item)
    record["status"] = "validated" if not uniq else "needs_review"
    record["review_reasons"] = uniq
    order = ["schema_version", "season", "slug", "status", "review_reasons", "event", "provenance", "teams",
             "uc_davis_players", "validation", "parser"]
    record = {k: record[k] for k in order}
    summary = Counter(c["result"] for c in row_checks + cross_checks)
    record["validation"] = {"summary": None, **record["validation"]}
    record["validation"]["summary"] = {
        "row_arithmetic": dict(Counter(c["result"] for c in row_checks)),
        "cross_section": dict(Counter(c["result"] for c in cross_checks)),
        "par_label": par_block["par_label"],
        "best4": best4["result"],
        "schedule_consistency": sched_check["result"],
        "rounds_vs_schedule": rounds_check["result"],
        "all_checks": dict(summary),
    }
    return record


# --------------------------------------------------------------------------- inventory & report


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def event_documents(season: str, ev: dict, recaps: dict, downloads: dict, root: Path) -> list[dict]:
    """Result documents for an event: schedule 'Complete Results' links, then recap-linked final PDFs."""
    docs = []
    for d in ev["result_documents"]:
        docs.append({**d, "link_source": "schedule page 'Complete Results' link"})
    if not docs:
        for url in ev["recap_urls"]:
            for link in recaps.get(url, {}).get("story_links", []):
                key = f"{season}/{link.get('file_name')}"
                if link.get("is_result_document") and key in downloads and \
                        downloads[key].get("saved_to") and not any(x["site_url"] == link["site_url"] for x in docs):
                    docs.append({"label": link["label"], "site_url": link["site_url"], "cdn_url": link["cdn_url"],
                                 "file_name": link["file_name"], "schedule_row_date": None,
                                 "link_source": f"recap story link ({url})"})
    for d in docs:
        key = f"{season}/{d['file_name']}"
        dl = downloads.get(key, {})
        local = PDF_DIR / season / d["file_name"]
        found = (root / local).exists()
        d["local_pdf"] = local.as_posix() if found else None
        d["sha256"] = sha256_file(root / local) if found else None
        d["download_log_sha256_matches"] = (dl.get("sha256") == d["sha256"]) if dl else None
        d["http_status"] = dl.get("http_status")
        d["bytes"] = dl.get("bytes")
        d["fetched_at_utc"] = dl.get("fetched_at_utc")
        also = []
        for url in ev["recap_urls"]:
            for link in recaps.get(url, {}).get("story_links", []):
                if link.get("is_result_document") and link["file_name"] == d["file_name"]:
                    alt = downloads.get(f"{season}/alt-path{link['site_url'].split('ucdavisaggies.com', 1)[1]}")
                    also.append({"recap_url": url, "linked_site_url": link["site_url"],
                                 "same_path": link["site_url"] == d["site_url"],
                                 "identical_bytes_if_different_path": None if link["site_url"] == d["site_url"]
                                 else (alt or {}).get("identical_to_schedule_linked_copy")})
        d["also_linked_from_recaps"] = also
    return docs


def recap_entries(ev: dict, recaps: dict, final_result: str | None) -> list[dict]:
    out = []
    sched = parse_schedule_result(final_result)
    for url in ev["recap_urls"]:
        r = recaps.get(url, {})
        notes = []
        if r.get("stage", "").startswith("final") and sched:
            for p in r.get("team_position_in_box_score", []):
                pos, _ = parse_pos(p.upper().replace("T-", "T"))
                if pos is not None and pos != sched["position"]:
                    notes.append(f"box-score UC Davis position '{p}' disagrees with schedule final result "
                                 f"'{final_result}'")
        out.append({
            "url": url,
            "linked_from_schedule_rows": r.get("linked_from_schedule_rows"),
            "stage": r.get("stage"),
            "http_status": r.get("http_status"),
            "headline": r.get("headline"),
            "has_box_score": r.get("has_box_score"),
            "states_team_finish": r.get("states_team_finish"),
            "team_finish_in_prose": r.get("team_finish_in_prose"),
            "team_position_in_box_score": r.get("team_position_in_box_score"),
            "states_uc_davis_individual_scores": r.get("states_uc_davis_individual_scores"),
            "mentions_shortened_or_suspended_play": r.get("mentions_shortened_or_suspended_play"),
            "uc_davis_names_in_box_score": r.get("uc_davis_names_in_box_score"),
            "uc_davis_players_with_score_like_tokens_in_prose": r.get(
                "uc_davis_players_with_score_like_tokens_in_prose"),
            "par_yardage_text": r.get("par_yardage_text"),
            "story_links": [{"label": l["label"], "url": l["url"], "is_result_document": l["is_result_document"]}
                            for l in r.get("story_links", [])],
            "classification_method": r.get("classification_method"),
            "notes": notes,
        })
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Regenerate the historical round-total records from the saved PDFs.")
    parser.add_argument("--root", type=Path, default=Path("."), help="repository root (default: current directory)")
    parser.add_argument("--output", type=Path, help=f"where to write the records (default: <root>/{OUTPUT_DIR})")
    args = parser.parse_args(argv)
    return generate(args.root, args.output or args.root / OUTPUT_DIR)


def generate(root: Path, output: Path) -> int:
    """Parse every saved PDF and write the records, inventory and report to `output`. Returns an exit status."""
    downloads = load_json(root / DOWNLOADS_FILE)
    recaps = load_json(root / RECAPS_FILE)
    identities = Identities.load(root, schedule.SEASONS)
    inventory: dict[str, Any] = {"generated_by": f"asa_golf.historical.pdf_records {PARSER_VERSION}", "seasons": {}}
    records_written = []
    audit_inputs: list[tuple[Path, ParsedPdf, dict]] = []
    for season in schedule.SEASONS:
        events = schedule.parse_schedule(season, root)
        inv_events = []
        out_dir = output / season
        out_dir.mkdir(parents=True, exist_ok=True)
        for stale in out_dir.glob("*.json"):
            stale.unlink()
        for ev in events:
            final_result = ev["schedule_results_by_day"][-1]["result"]
            docs = event_documents(season, ev, recaps, downloads, root)
            inv_docs = []
            for d in docs:
                entry = {k: d[k] for k in ("label", "link_source", "site_url", "cdn_url", "file_name", "local_pdf",
                                           "sha256", "download_log_sha256_matches", "http_status", "bytes",
                                           "fetched_at_utc", "also_linked_from_recaps")}
                if d["local_pdf"] is None:
                    entry.update({"parse_status": "not_downloaded"})
                    inv_docs.append(entry)
                    continue
                doc = parse_pdf(root / d["local_pdf"])
                entry.update({
                    "page_count": doc.page_count,
                    "text_extractable": doc.text_extractable,
                    "chars_per_page": doc.chars_per_page,
                    "needs_ocr": not doc.text_extractable,
                    "pdf_producer": doc.producer,
                    "pdf_creator": doc.creator,
                    "generator": doc.header.get("generator"),
                    "detected_formats": {k: {"pages": v, "description": FORMAT_LABELS.get(k, k)}
                                         for k, v in doc.sections().items()},
                    "rounds": doc.n_rounds,
                    "pdf_header": doc.header,
                    "venue": {
                        "tournament_name_in_pdf": doc.header.get("tournament_name"),
                        "course": doc.header.get("course"),
                        "location": doc.header.get("location"),
                        "subtitle_or_tees_line": doc.header.get("subtitle_line"),
                        "par_printed": doc.header.get("par_printed"),
                        "yardage_printed": doc.header.get("yardage_printed"),
                        "hole_table_par_derived": (doc.course_tables.get("All rounds") or {}).get("par_sum") or next(
                            (t["par_sum"] for t in doc.course_tables.values() if t.get("par_sum")), None),
                        "hole_table_yards_derived": (doc.course_tables.get("All rounds") or {}).get("yards_sum") or
                        next((t["yards_sum"] for t in doc.course_tables.values() if t.get("yards_sum")), None),
                    },
                })
                if not doc.text_extractable:
                    entry["parse_status"] = "flagged_needs_ocr"
                    inv_docs.append(entry)
                    continue
                doc_meta = {"link_source": d["link_source"], "label": d["label"], "site_url": d["site_url"],
                            "cdn_url": d["cdn_url"], "local_pdf": d["local_pdf"], "sha256": d["sha256"],
                            "fetched_at_utc": d["fetched_at_utc"]}
                rec = build_record(season, ev, doc_meta, doc, recaps, identities)
                path = out_dir / f"{ev['slug']}.json"
                path.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                records_written.append((season, ev, rec, path))
                audit_inputs.append((path, doc, rec))
                entry.update({"parse_status": "parsed", "record": (OUTPUT_DIR / season / path.name).as_posix(),
                              "record_status": rec["status"],
                              "review_reason_codes": sorted({r["code"] for r in rec["review_reasons"]})})
                inv_docs.append(entry)
            inv_events.append({
                "season": season,
                "slug": ev["slug"],
                "event_name": ev["event_name"],
                "tournament_group_header": ev["tournament_header"],
                "dates": ev["dates"],
                "start_date": ev["start_date"],
                "end_date": ev["end_date"],
                "location": ev["locations"][0] if ev["locations"] else None,
                "home_away": ev["home_away"],
                "schedule_url": ev["schedule_url"],
                "schedule_game_ids": ev["schedule_game_ids"],
                "schedule_results_by_day": ev["schedule_results_by_day"],
                "has_schedule_result_pdf": bool(ev["result_documents"]),
                "result_documents": inv_docs,
                "recaps": recap_entries(ev, recaps, final_result),
                "recap_urls": ev["recap_urls"],
                "other_linked_documents_not_downloaded": list({l["url"]: {"label": l["label"], "url": l["url"],
                     "reason": "partial (day-one) results superseded by the final PDF" if l["is_result_document"]
                     else "external live-scoring link; not accessed (outside allowed domains)"}
                    for url in ev["recap_urls"] for l in recaps.get(url, {}).get("story_links", [])
                    if l["url"] not in {x["site_url"] for x in inv_docs} and not (
                        l["is_result_document"] and l["file_name"] in {x["file_name"] for x in inv_docs})
                    and not l["url"].rstrip("/").endswith("ucdavisaggies.com")
                }.values()),
            })
        inventory["seasons"][season] = {"schedule_url": schedule.SEASONS[season]["schedule_url"],
                                        "schedule_file": schedule.schedule_file(season).as_posix(),
                                        "schedule_file_sha256": sha256_file(root / schedule.schedule_file(season)),
                                        "events": inv_events}
    (output / "inventory.json").write_text(json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "inventory.md").write_text(render_inventory_md(inventory), encoding="utf-8")
    (output / "report.md").write_text(render_report(inventory, records_written), encoding="utf-8")
    for season, ev, rec, path in records_written:
        print(f"{season} {ev['slug']:<55} {rec['status']:<13} "
              f"teams={len(rec['teams']):>2} ucd={len(rec['uc_davis_players'])} "
              f"reasons={sorted({r['code'] for r in rec['review_reasons']})}")
    problems = privacy_audit(audit_inputs, root, output)
    n_keys = len(set().union(*(competitor_name_keys(d) for _, d, _ in audit_inputs)))
    if problems:
        print(f"PRIVACY AUDIT FAILED: {len(problems)} occurrence(s) of other schools' player names in outputs:",
              file=sys.stderr)
        for pr_ in problems:
            print("  " + pr_, file=sys.stderr)
        return 2
    print(f"privacy audit passed: none of {n_keys} other-school player names found in any generated file")
    return 0


def competitor_name_keys(doc: ParsedPdf) -> set[str]:
    """First-two-token keys of every non-UC Davis player row (kept in memory only, never written)."""
    keys = set()
    for r in doc.rows:
        d = r.data
        if d["type"] != "player":
            continue
        if r.section in ("bf_team_breakdown", "gs_team_player_breakdown"):
            if (r.owner_team or "").startswith(UCD):
                continue
            name = d.get("name") or d.get("name_team", "")
        elif r.section == "gs_individuals":
            if d["team"].startswith(UCD):
                continue
            name = d["name"]
        else:
            if split_ucd(d.get("name_team", "")):
                continue
            name = d.get("name_team", "")
        toks = [t for t in name.replace("*", " ").split() if t]
        if len(toks) >= 2:
            keys.add(f"{toks[0]} {toks[1]}")
    return keys


def privacy_audit(docs: list[tuple[Path, ParsedPdf, dict]], root: Path, output: Path) -> list[str]:
    """Fail if any other school's player name (first two tokens) appears in a generated file."""
    problems = []
    all_ucd = {n for _, _, rec in docs for p in rec["uc_davis_players"] for n in (p["name"], p["name_as_printed"])}
    all_keys = set()
    for path, doc, rec in docs:
        keys = competitor_name_keys(doc)
        all_keys |= keys
        allowed = {n for p in rec["uc_davis_players"] for n in (p["name"], p["name_as_printed"])}
        text = path.read_text(encoding="utf-8")
        for n in sorted(allowed, key=len, reverse=True):
            text = text.replace(n, " ")
        problems += [f"{path.name}: '{k}'" for k in keys if k in text]
    global_files = [output / f for f in ("inventory.json", "inventory.md", "report.md")]
    global_files += [root / DOWNLOADS_FILE, root / RECAPS_FILE]
    for path in global_files:
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        for n in sorted(all_ucd, key=len, reverse=True):
            text = text.replace(n, " ")
        problems += [f"{path.name}: '{k}'" for k in all_keys if k in text]
    return problems


def md_escape(s) -> str:
    return str(s).replace("|", "\\|") if s is not None else ""


def render_inventory_md(inv: dict) -> str:
    out = ["# Inventory - UC Davis women's golf official results, 2021-22 and 2022-23", "",
           "Generated by `asa_golf.historical.pdf_records` from the saved official schedule pages, the downloaded PDFs, "
           "`downloads.json` and `recaps.json`. Machine-readable version: `inventory.json`.", ""]
    for season, s in inv["seasons"].items():
        evs = s["events"]
        n_pdf = sum(1 for e in evs if e["result_documents"])
        out += [f"## {season}", "", f"Schedule page: <{s['schedule_url']}> (saved copy `{s['schedule_file']}`, "
                                    f"sha256 `{s['schedule_file_sha256'][:16]}...`)", "",
                f"{len(evs)} events; {sum(e['has_schedule_result_pdf'] for e in evs)} with a schedule-linked "
                f"result PDF; {n_pdf} with any official result PDF.", "",
                "| Event (schedule) | Dates | Location (schedule) | Final (schedule) | Result PDF | Source of link "
                "| Pages | Text | Formats | Course / par / yards (PDF) | Recaps |",
                "|---|---|---|---|---|---|---|---|---|---|---|"]
        for e in evs:
            docs = e["result_documents"] or [None]
            for d in docs:
                rec_cnt = len(e["recaps"])
                if d is None:
                    out.append(f"| {md_escape(e['event_name'])} | {e['start_date']} - {e['end_date']} | "
                               f"{md_escape(e['location'])} | {md_escape(e['schedule_results_by_day'][-1]['result'])}"
                               f" | none | - | - | - | - | - | {rec_cnt} |")
                    continue
                v = d.get("venue", {})
                par = v.get("par_printed")
                par_txt = (f"par {par} (printed)" if par else
                           (f"par {v['hole_table_par_derived']} (sum of printed hole table)"
                            if v.get("hole_table_par_derived") else "par not printed"))
                yards = v.get("yardage_printed") or v.get("hole_table_yards_derived")
                yards_txt = f", {yards} yds" + (" (printed)" if v.get("yardage_printed") else
                                                 " (hole table sum)") if yards else ""
                link = "schedule" if d["link_source"].startswith("schedule") else "recap"
                out.append(
                    f"| {md_escape(e['event_name'])} | {e['start_date']} - {e['end_date']} | "
                    f"{md_escape(e['location'])} | {md_escape(e['schedule_results_by_day'][-1]['result'])} | "
                    f"[{d['file_name']}]({d['cdn_url']}) sha256 `{(d['sha256'] or '')[:12]}...` | {link} | "
                    f"{d.get('page_count', '-')} | {'yes' if d.get('text_extractable') else 'NO (needs OCR)'} | "
                    f"{', '.join(d.get('detected_formats', {}).keys())} | "
                    f"{md_escape(v.get('course'))}, {md_escape(v.get('location'))}; {par_txt}{yards_txt} | "
                    f"{rec_cnt} |")
        out += ["", f"### {season} recaps", "",
                "Automatic, heuristic classification of the official UC Davis recap stories (verify manually). "
                "No records are built from recap prose.", "",
                "| Event | Recap date / stage | Headline | Team finish stated | UC Davis individual scores stated "
                "| Box score | Par/yards line | Notes |", "|---|---|---|---|---|---|---|---|"]
        for e in evs:
            for r in e["recaps"]:
                dated = re.search(r"/news/(\d{4}/\d{1,2}/\d{1,2})/", r["url"])
                date = dated.group(1) if dated else r["url"]
                tf = ("yes" if r["states_team_finish"] else "no") + (
                    f" ({', '.join((r['team_finish_in_prose'] or []) + [f'box: {x}' for x in r['team_position_in_box_score'] or []])})"
                    if r["states_team_finish"] else "")
                inds = "yes" if r["states_uc_davis_individual_scores"] else "no"
                out.append(f"| {md_escape(e['event_name'])} | [{date}]({r['url']}) {md_escape((r['stage'] or '').split(' (')[0])} | "
                           f"{md_escape(r['headline'])} | {md_escape(tf)} | {inds} | "
                           f"{'yes' if r['has_box_score'] else 'no'} | {md_escape(r['par_yardage_text'] or '')} | "
                           f"{md_escape('; '.join(r['notes']))} |")
        others = [(e["event_name"], o) for e in evs for o in e["other_linked_documents_not_downloaded"]]
        if others:
            out += ["", f"### {season} other links found in recaps (not downloaded)", ""]
            for name, o in others:
                out.append(f"- {name}: {o['label']} - `{o['url']}` - {o['reason']}")
        out.append("")
    return "\n".join(out) + "\n"


def render_report(inv: dict, written: list) -> str:
    recs = {(s, ev["slug"]): rec for s, ev, rec, _ in written}
    paths = {(s, ev["slug"]): (OUTPUT_DIR / s / p.name).as_posix() for s, ev, _, p in written}
    all_events = [e for s in inv["seasons"].values() for e in s["events"]]
    all_docs = [(e, d) for e in all_events for d in e["result_documents"]]
    o = ["# Report - UC Davis women's golf round-total dataset, 2021-22 and 2022-23", "",
         f"Generated by `asa_golf.historical.pdf_records` {PARSER_VERSION} (pypdf {pypdf.__version__}). Every number below is "
         "computed from the files in this folder; re-running the script regenerates this report.", ""]

    # ---- summary
    o += ["## Summary", ""]
    for season, s in inv["seasons"].items():
        evs = s["events"]
        sched = [e for e in evs if e["has_schedule_result_pdf"]]
        recap_pdf = [e for e in evs if not e["has_schedule_result_pdf"] and e["result_documents"]]
        none = [e for e in evs if not e["result_documents"]]
        o.append(f"- **{season}**: {len(evs)} events on the schedule page; {len(sched)} with a schedule-linked "
                 f"'Complete Results' PDF; {len(recap_pdf)} more with a final-results PDF linked only from a UC Davis "
                 f"recap story; {len(none)} recap-only (no official PDF found): "
                 f"{', '.join(e['event_name'] for e in none) or 'none'}.")
    n_ok = sum(1 for r in recs.values() if r["status"] == "validated")
    o += [f"- PDFs downloaded: {len(all_docs)} ({sum(1 for _, d in all_docs if d['link_source'].startswith('schedule'))}"
          f" schedule-linked + {sum(1 for _, d in all_docs if not d['link_source'].startswith('schedule'))} "
          f"recap-linked), all byte-identical to the download log (SHA-256).",
          f"- Text extraction: {sum(1 for _, d in all_docs if d.get('text_extractable'))}/{len(all_docs)} PDFs "
          f"have extractable text on every page; OCR needed for "
          f"{sum(1 for _, d in all_docs if d.get('needs_ocr'))}.",
          f"- Records written: {len(recs)}; status `validated`: {n_ok}; `needs_review`: {len(recs) - n_ok}.",
          "- Hard restrictions honoured: only ucdavisaggies.com and its Sidearm CDN were requested (>= 1.5 s "
          "apart, browser User-Agent); no Clippd domain or external results site was accessed; no player-level "
          "data for other schools is written anywhere (other schools appear only as team rows); no hole-by-hole "
          "scores were inferred.", ""]

    # ---- events table
    o += ["## 1. Events per season", "",
          "| Season | Event (schedule name) | Dates | Final result (schedule) | Official result PDF | Recaps "
          "(final recap: team finish / UC Davis scores) | Record | Status |",
          "|---|---|---|---|---|---|---|---|"]
    for e in all_events:
        finals = [r for r in e["recaps"] if (r["stage"] or "").startswith("final")]
        fr = finals[-1] if finals else None
        rtxt = f"{len(e['recaps'])}" + (f" ({'yes' if fr['states_team_finish'] else 'no'} / "
                                        f"{'yes' if fr['states_uc_davis_individual_scores'] else 'no'})" if fr else "")
        if e["result_documents"]:
            for d in e["result_documents"]:
                key = (e["season"], e["slug"])
                src = "schedule" if d["link_source"].startswith("schedule") else "recap link only"
                o.append(f"| {e['season']} | {md_escape(e['event_name'])} | {e['start_date']} - {e['end_date']} | "
                         f"{md_escape(e['schedule_results_by_day'][-1]['result'])} | `{d['file_name']}` ({src}) | "
                         f"{rtxt} | `{paths.get(key, '-')}` | {recs[key]['status'] if key in recs else '-'} |")
        else:
            o.append(f"| {e['season']} | {md_escape(e['event_name'])} | {e['start_date']} - {e['end_date']} | "
                     f"{md_escape(e['schedule_results_by_day'][-1]['result'])} | none (recap only) | {rtxt} | - | - |")
    o += ["", "Schedule naming notes: the schedule groups the 2021-22 'Gunrock Invitational' rows under the "
              "current tournament header 'The Causeway Invitational', and the 2022-23 'University of Hawaii' rows "
              "under 'Anuenue Spring Break Classic'; the 2022-23 'Lamkin Invitational' PDF is titled 'San Diego "
              "State Classic'. Records keep the schedule row name as `event_name` and also store the group header "
              "and the PDF title.", ""]

    # ---- text extraction
    o += ["## 2. Text extraction findings", "",
          "| PDF | Pages | Min chars/page | Generator (PDF producer) | Detected sections (pages) |",
          "|---|---|---|---|---|"]
    for e, d in all_docs:
        fm = "; ".join(f"{k} ({','.join(map(str, v['pages']))})" for k, v in d.get("detected_formats", {}).items())
        o.append(f"| `{e['season']}/{d['file_name']}` | {d.get('page_count')} | {min(d.get('chars_per_page') or [0])} "
                 f"| {d.get('generator')} ({md_escape(d.get('pdf_producer'))}) | {fm} |")
    gens = Counter(d.get("generator") for _, d in all_docs)
    bf_names = ", ".join(f"{e['event_name']} {e['start_date'][:4]}" for e, d in all_docs
                         if d.get("generator") == "BirdieFire")
    o += ["", "All PDFs are born-digital (iText/Golfstat, PDFium, Quartz/Safari print, ReportLab/BirdieFire, "
              "PyPDF2/BirdieFire); none is image-only, so no OCR was needed. Two report generators occur: "
              f"**Golfstat** ({gens.get('Golfstat', 0)} PDFs) and **BirdieFire** ({gens.get('BirdieFire', 0)} PDFs: "
              f"{bf_names}). "
              "Format variants handled: golfstat 'Team Scores' with 3 rounds and a 1-round variant without a "
              "total column (Causeway 2023), golfstat leaderboards with WD/'A'/'W' round codes and short rows, "
              "golfstat seeded team blocks with '0' for an unplayed round, BirdieFire team standings that leave "
              "the position blank for tied teams, BirdieFire rows that wrap long school names over several lines, "
              "and BirdieFire DQ/WD rows. Statistics pages are recognised and skipped on purpose.", ""]

    # ---- parse results
    o += ["## 3. Parse results per event", "",
          "| Event | Rounds | Teams | UC Davis players (lineup + individual) | Team rows from | UC Davis rows from | "
          "Lines: parsed rows / skipped / unparsed | UC Davis lines accounted | Cross-section checks |",
          "|---|---|---|---|---|---|---|---|---|"]
    for (season, slug), r in recs.items():
        la = r["validation"]["line_accounting"]
        roles = la["by_role"]
        lineup = sum(1 for p in r["uc_davis_players"] if p.get("entry_type") == "team_lineup")
        indiv = sum(1 for p in r["uc_davis_players"] if p.get("entry_type") == "individual")
        cs = Counter(c["result"] for c in r["validation"]["cross_section"])
        o.append(f"| {season} {md_escape(r['event']['schedule']['event_name'])} | {r['event']['derived']['rounds']} | "
                 f"{len(r['teams'])} | {len(r['uc_davis_players'])} ({lineup} + {indiv}) | "
                 f"{r['provenance']['team_rows_from']} | {r['provenance']['uc_davis_players_from']} | "
                 f"{roles.get('row', 0)} / {roles.get('skipped', 0) + roles.get('course_table', 0)} / "
                 f"{len(la['unparsed_lines'])} | {la['uc_davis_lines_total'] - len(la['uc_davis_lines_unaccounted'])}"
                 f"/{la['uc_davis_lines_total']} | {cs.get('pass', 0)} pass, {cs.get('fail', 0)} fail |")
    o += ["", "Every line of every PDF is classified (row, header, boilerplate, blank, metadata, skipped "
              "statistics, course table, or unparsed). Unparsed lines would be listed in each record under "
              "`validation.line_accounting.unparsed_lines` (text withheld for non-UC Davis lines).", ""]

    # ---- validation
    o += ["## 4. Validation outcomes", "",
          "Checks per record: (a) every team row and UC Davis player row: sum of round strokes = printed total; "
          "(b) to-par consistency: implied par per round = (total - to-par) / rounds must be identical across all "
          "team rows and across all UC Davis player rows, and team par = 4 x player par; par is labelled DERIVED "
          "unless the PDF prints it (BirdieFire 'Par-Yardage'); (c) UC Davis team round strokes = sum of the best 4 "
          "lineup scores, only when exactly 5 lineup players are identified; (d) cross-section agreement where a PDF "
          "repeats the same rows in several sections; (e) UC Davis final position, tie flag and field size against "
          "the schedule page; (f) rounds in the PDF vs scheduled days.", "",
          "| Event | Row sums (pass/fail/n.a.) | Par (label) | Team par/rd | Rows consistent | Best-4 | "
          "Schedule match | Status | Review reason codes |", "|---|---|---|---|---|---|---|---|---|"]
    for (season, slug), r in recs.items():
        v = r["validation"]
        ra = Counter(c["result"] for c in v["row_arithmetic"])
        par = v["par"]
        pval = (par["printed_in_pdf"] or {}).get("value") or (par["derived_per_player_round"] or {}).get("value")
        tval = (par["derived_per_team_round"] or {}).get("value")
        cons = all(x.get("rows_consistent", True) for x in (par["derived_per_player_round"] or {},
                                                            par["derived_per_team_round"] or {})) and \
            par.get("team_vs_player_consistent", True)
        o.append(f"| {season} {md_escape(r['event']['schedule']['event_name'])} | {ra.get('pass', 0)}/"
                 f"{ra.get('fail', 0)}/{ra.get('not_applicable', 0)} | {pval:g} ({par['par_label']}) | "
                 f"{f'{tval:g}' if tval is not None else 'team to-par not printed'} | {'yes' if cons else 'NO'} | "
                 f"{v['uc_davis_best4']['result']} | {v['schedule_consistency']['result']} | **{r['status']}** | "
                 f"{', '.join(sorted({x['code'] for x in r['review_reasons']})) or '-'} |")
    o.append("")

    # ---- manual review list
    o += ["## 5. Manual-review list", ""]
    names = defaultdict(list)
    for (season, slug), r in recs.items():
        for p in r["uc_davis_players"]:
            if p["canonical_name"] is None:
                names[(season, p["name"])].append(f"{r['event']['schedule']['event_name']} (p.{p['source']['page']}, "
                                                  f"{p.get('entry_type') or 'entry type unknown'}, "
                                                  f"printed '{p['name_as_printed']}')")
    o += ["### 5.1 UC Davis names not on the season roster (canonical_name = null)", "",
          "These players are listed for UC Davis in the official PDFs but do not exactly match the roster supplied "
          "for that season and are not confirmed aliases. They were not mapped to anyone.", ""]
    for (season, name), where in sorted(names.items()):
        o.append(f"- **{name}** ({season}): {len(where)} event(s) - " + "; ".join(where))
    if not names:
        o.append("- none")
    o.append("")
    o += ["### 5.2 Unparseable lines", ""]
    unp = [(r, u) for r in recs.values() for u in r["validation"]["line_accounting"]["unparsed_lines"]]
    o += [f"- {r['slug']}: page {u['page']} line {u['line_index']} ({u['section']}): {u['text']}" for r, u in unp] \
        or ["- none: every line in every PDF was parsed, recognised as boilerplate/header, or deliberately skipped "
            "(statistics pages)."]
    o.append("")
    o += ["### 5.3 Missing rounds for UC Davis players", ""]
    miss = [(r, p) for r in recs.values() for p in r["uc_davis_players"] if p.get("missing_rounds")]
    o += [f"- {r['slug']}: {p['name']} rounds {p['missing_rounds']}" for r, p in miss] or [
        "- none: every UC Davis player has a numeric score for every round printed."]
    o.append("")
    o += ["### 5.4 Mismatched totals and other data discrepancies", ""]
    data_reasons = [(r, x) for r in recs.values() for x in r["review_reasons"] if x["severity"] == "data"]
    o += [f"- {r['slug']}: `{x['code']}` - {x['detail']}" for r, x in data_reasons] or ["- none"]
    o.append("")
    o += ["### 5.5 Verification gaps and completeness questions", ""]
    gaps = [(r, x) for r in recs.values() for x in r["review_reasons"] if x["severity"] in ("verification-gap",
                                                                                          "completeness")]
    for r, x in gaps:
        line = f"- {r['slug']}: `{x['code']}` - {x['detail']}"
        if x["code"] == "best4_cannot_verify" and r["validation"]["uc_davis_best4"].get("informational_sum_of_4"):
            eq = all(i["equal"] for i in r["validation"]["uc_davis_best4"]["informational_sum_of_4"])
            line += (f" (informational: the sum of the 4 UC Davis players equals the team score in every round: "
                     f"{'yes' if eq else 'no'})")
        o.append(line)
    if not gaps:
        o.append("- none")
    o.append("")
    o += ["### 5.6 Team-level ambiguities", ""]
    amb = [(r, x) for r in recs.values() for x in r["review_reasons"] if x["code"] == "duplicate_team_name"]
    o += [f"- {r['slug']}: {x['detail']}" for r, x in amb] or ["- none"]
    o.append("")
    o += ["### 5.7 Recap observations (not used to build records)", ""]
    rnotes = [(e, r, n) for e in all_events for r in e["recaps"] for n in r["notes"]]
    o += [f"- {e['season']} {e['event_name']}: <{r['url']}> - {n}" for e, r, n in rnotes]
    for (season, slug), r in recs.items():
        xref = r["validation"]["par"].get("recap_cross_reference")
        for n_ in (xref or {}).get("notes", []):
            o.append(f"- {season} {r['event']['schedule']['event_name']}: {n_} "
                     f"(recap line '{xref['statements'][0]['text']}'; PDF value kept)")
    if not rnotes and not any((r["validation"]["par"].get("recap_cross_reference") or {}).get("notes")
                              for r in recs.values()):
        o.append("- none")
    o.append("")

    # ---- recaps
    rec_all = [(e, r) for e in all_events for r in e["recaps"]]
    finals = [(e, r) for e, r in rec_all if (r["stage"] or "").startswith("final")]
    o += ["## 6. Recap inventory summary", "",
          f"- {len(rec_all)} recap links ({len({r['url'] for _, r in rec_all})} unique URLs), all HTTP "
          f"{', '.join(sorted({str(r['http_status']) for _, r in rec_all}))}; {len(finals)} are dated on/after "
          f"the event's last scheduled day.",
          f"- Final-day recaps stating the team finish: {sum(1 for _, r in finals if r['states_team_finish'])}"
          f"/{len(finals)}; stating UC Davis individual scores: "
          f"{sum(1 for _, r in finals if r['states_uc_davis_individual_scores'])}/{len(finals)}; with a box score: "
          f"{sum(1 for _, r in finals if r['has_box_score'])}/{len(finals)}.",
          "- Classification is an automatic regex heuristic run on the article text in memory (the HTML was not "
          "saved, so no other school's player names were written); treat the flags as pointers for manual "
          "reading. Per-recap details are in `inventory.json` / `inventory.md`.",
          "- Recap-only events (no official PDF found) and what their final recap offers:"]
    for e in all_events:
        if e["result_documents"]:
            continue
        fr = [r for r in e["recaps"] if (r["stage"] or "").startswith("final")]
        fr = fr[-1] if fr else None
        if fr:
            o.append(f"  - {e['season']} {e['event_name']} ({e['start_date']} - {e['end_date']}, schedule final "
                     f"'{e['schedule_results_by_day'][-1]['result']}'): team finish stated: "
                     f"{'yes' if fr['states_team_finish'] else 'no'}; UC Davis individual scores stated: "
                     f"{'yes' if fr['states_uc_davis_individual_scores'] else 'no'}; box score: "
                     f"{'yes' if fr['has_box_score'] else 'no'}; links to a results PDF: "
                     f"{'yes' if any(l['is_result_document'] for l in fr['story_links']) else 'no'}.")
    o.append("")

    # ---- recommendations
    o += ["## 7. Recommendations", "",
          "1. Resolve the non-roster UC Davis names in 5.1 against official roster archives before import "
          "(they played in 2021-22 / 2022-23 events but are absent from the roster lists supplied, or appear under "
          "a longer surname). Do not auto-map them; keep `canonical_name` null until confirmed.",
          "2. Import `validated` records as-is. For `needs_review` records, the UC Davis rows are internally "
          "consistent unless a `data` reason names UC Davis; identity reasons only block the player mapping, not "
          "the scores.",
          "3. Treat the three 2022-23 spring PDFs (Valley, San Diego State Classic/Lamkin, Causeway) as official "
          "UC Davis documents discovered via recap story links (not the schedule page); keep `pdf_link_source` "
          "with each record.",
          "4. The 2022-23 Causeway Invitational PDF has a single round; the final recap says play was suspended "
          "after one round because of weather, so a 1-round record is expected - confirm and accept.",
          "5. The remaining 2022-23 recap-only events (Anuenue Spring Break Classic / 'University of Hawaii', "
          "Wyoming Cowgirl Classic, Big West Championships) have no official PDF on ucdavisaggies.com; their "
          "recaps state the team finish and UC Davis scores in prose/box scores, but per the rules no records "
          "were built from prose. Obtain official result documents from an allowed source before adding them.",
          "6. Par per round: " + "; ".join(
              f"{r['event']['schedule']['event_name']} {r['event']['schedule']['start_date'][:4]} "
              f"{((r['validation']['par']['printed_in_pdf'] or {}).get('value') or (r['validation']['par']['derived_per_player_round'] or {}).get('value')):g} "
              f"({'printed' if r['validation']['par']['printed_in_pdf'] else 'derived'}"
              f"{', hole table ' + str(r['validation']['par']['from_printed_hole_table']['par']) if r['validation']['par'].get('from_printed_hole_table') else ''})"
              for r in recs.values()) + ". Store the label with the value: only the BirdieFire PDFs print par; "
          "golfstat values are DERIVED from to-par (and, where a hole table is printed, from summing it).",
          "7. Keep competitor data at team level only (as stored here). The Golfstat team section used for "
          "Badger 2021-22 and Valley 2021-22 does not print team to-par, so `to_par` is null there rather than "
          "computed.",
          ""]
    o += ["## 8. Files", "",
          "- `data/raw/ucdavis/results/<season>/*.pdf` - official result PDFs exactly as downloaded "
          "(`data/raw/ucdavis/downloads.json` has URL, HTTP status, bytes, SHA-256, time).",
          "- `data/raw/ucdavis/schedule/<season>.html` - saved official schedule pages used as input.",
          "- `data/raw/ucdavis/recaps.json` - classification of the official recap stories (no article text).",
          f"- `{OUTPUT_DIR.as_posix()}/<season>/<slug>.json` - one per parsed PDF: event metadata, provenance, "
          "`teams`, `uc_davis_players`, `validation`, `status`, `review_reasons`.",
          f"- `{OUTPUT_DIR.as_posix()}/inventory.json`, `inventory.md` - one entry per schedule event: schedule "
          "data, PDF links/hash/pages/formats/venue, recap URLs and classification.",
          "- `src/asa_golf/historical/pdf_records.py` (offline parser; regenerates the records, the inventory and "
          "this report) and `schedule.py` (schedule-page parser).", ""]
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    sys.exit(main())
