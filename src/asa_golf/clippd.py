import json
import re
from collections import Counter
from pathlib import Path

from .schemas import (
    CourseRound,
    ExcludedEntry,
    PlayerResult,
    PlayerRound,
    TeamLeaderboard,
    TeamResult,
    TeamRound,
    TournamentData,
)

_PUSH_RE = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_LEADERBOARD_RE = re.compile(r'\{"playerLeaderboard":')
TEAM_SCHOOL = "UC Davis"
SCOREBOARD_URL = "https://scoreboard.clippd.com"
LEGACY_COURSE_ID = "legacy"


def _rsc_text(html: str) -> str:
    return "".join(json.loads(chunk) for chunk in _PUSH_RE.findall(html))


def _leaderboard(html: str) -> dict:
    text = _rsc_text(html)
    match = _LEADERBOARD_RE.search(text)
    if match is None:
        raise ValueError("no playerLeaderboard payload found")
    obj, _ = json.JSONDecoder().raw_decode(text[match.start():])
    return obj


def read_board(path: Path) -> dict:
    """Leaderboard payload of a saved Clippd tournament page (player or team view)."""
    return _leaderboard(Path(path).read_text(encoding="utf-8"))


def source_url(board: dict) -> str:
    view = board.get("type") or "player"
    return f"{SCOREBOARD_URL}/tournaments/{board['tournament']['tournamentId']}/scoring/{view}"


def has_team_results(board: dict) -> bool:
    return bool((board.get("teamLeaderboard") or {}).get("results"))


def _cancelled_rounds(meta: dict) -> set[int]:
    # roundStatuses is keyed by roundId and is not listed in round order.
    return {int(s["roundId"]) for s in meta.get("roundStatuses") or [] if s.get("status") == "CANCELLED"}


def _is_legacy(course: dict) -> bool:
    return (course.get("courseId") or LEGACY_COURSE_ID) == LEGACY_COURSE_ID


def _course_key(course: dict, meta: dict) -> tuple[str, str]:
    """Clippd course id and name.

    Golfstat-imported events share the course id "legacy" and leave the course name blank, so they get a
    per-tournament key and take the course name from the tournament record.
    """
    if not _is_legacy(course):
        return course["courseId"], course["courseName"]
    name = course.get("courseName") or meta.get("course") or meta.get("venue")
    if not name:
        raise ValueError(f"tournament {meta['tournamentId']}: course has no id and no name")
    return f"{LEGACY_COURSE_ID}:{meta['tournamentId']}", name


def _skip_reason(result: dict, round_count: int, cancelled: set[int]) -> str | None:
    rounds = result.get("rounds", [])
    if len(rounds) != round_count:
        return f"has {len(rounds)} rounds, expected {round_count}"
    to_par = result.get("scores", [])
    for i, rnd in enumerate(rounds):
        if rnd["roundId"] in cancelled:
            continue
        strokes = rnd.get("strokes") or []
        if rnd.get("playerStatus") == "SUBSTITUTE" or not strokes or any(s is None for s in strokes):
            return "substitute or missing hole scores"
        if i < len(to_par) and isinstance(to_par[i], int) and to_par[i] >= 100000:
            return "sentinel to-par values"
    return None


def load_tournament(path: Path) -> TournamentData:
    return parse_tournament(read_board(path))


def parse_tournament(board: dict) -> TournamentData:
    meta = board["tournament"]
    lb = board["playerLeaderboard"]
    cancelled = _cancelled_rounds(meta)

    round_ids = [c["roundId"] for c in lb["courses"]]
    if len(round_ids) != len(set(round_ids)):
        raise ValueError(f"{meta['tournamentName']}: more than one course in a round is not supported")
    if len({c.get("courseLabel") for c in lb["courses"] if _is_legacy(c)}) > 1:
        raise ValueError(f"{meta['tournamentName']}: legacy courses cannot be told apart")

    courses = []
    for c in lb["courses"]:
        course_id, course_name = _course_key(c, meta)
        courses.append(
            CourseRound(
                round_number=c["roundId"],
                course_id=course_id,
                course_name=course_name,
                pars=c["pars"],
                yards=c["yards"],
                total_par=c["totalPar"],
                total_yards=c["totalYards"],
                status="CANCELLED" if c["roundId"] in cancelled else "ACTIVE",
            )
        )
    round_count = len(courses)

    players: list[PlayerResult] = []
    excluded: list[ExcludedEntry] = []
    for result in lb["results"]:
        name = result.get("playerName", "")
        school = result.get("schoolName") or ""
        if school != TEAM_SCHOOL:
            continue
        reason = _skip_reason(result, round_count, cancelled)
        if reason:
            excluded.append(ExcludedEntry(player_name=name, school_name=school, reason=reason))
            continue
        rounds = [
            PlayerRound(
                round_number=rnd["roundId"],
                strokes=rnd["strokes"],
                total_strokes=result["strokes"][i],
                starting_hole=rnd.get("startingHole"),
            )
            for i, rnd in enumerate(result["rounds"])
            if rnd["roundId"] not in cancelled
        ]
        players.append(
            PlayerResult(
                clippd_player_id=str(result["playerId"]),
                player_name=name,
                school_name=school,
                entry_type=result.get("playerType"),
                team_label=result.get("teamLabel"),
                rounds=rounds,
                total_strokes=result["totalStrokes"],
            )
        )

    return TournamentData(
        clippd_tournament_id=str(meta["tournamentId"]),
        name=meta["tournamentName"],
        gender=meta["gender"],
        start_date=meta["startDate"],
        end_date=meta["endDate"],
        venue=meta["venue"],
        is_complete=meta.get("isComplete"),
        team_counting_scores=meta.get("numTeamScoring"),
        courses=courses,
        players=players,
        excluded=excluded,
    )


def load_team_results(path: Path) -> TeamLeaderboard:
    return parse_team_results(read_board(path))


def parse_team_results(board: dict) -> TeamLeaderboard:
    """Team leaderboard for every school in the field. Only team-level fields are read."""
    meta = board["tournament"]
    if not has_team_results(board):
        raise ValueError(f"tournament {meta['tournamentId']}: page has no team leaderboard")
    tl = board["teamLeaderboard"]
    cancelled = _cancelled_rounds(meta)
    counting = meta["numTeamScoring"]
    pars = {c["roundId"]: c["totalPar"] for c in tl["courses"]}
    ranks = Counter(r.get("currentRank") for r in tl["results"])

    teams = []
    for r in tl["results"]:
        rounds = []
        # strokes and scores (to-par) are listed in round order
        for i, (strokes, to_par) in enumerate(zip(r["strokes"], r["scores"])):
            round_number = i + 1
            if round_number in cancelled or not strokes:
                continue
            if round_number not in pars:
                raise ValueError(f"{r['schoolName']}: score for round {round_number}, which has no course setup")
            if strokes - counting * pars[round_number] != to_par:
                raise ValueError(f"{r['schoolName']} round {round_number}: to-par {to_par} does not match {strokes}")
            rounds.append(TeamRound(round_number=round_number, strokes=strokes, to_par=to_par))
        position = r.get("currentRank")
        teams.append(
            TeamResult(
                clippd_school_id=str(r["schoolId"]),
                school_name=r["schoolName"],
                team_label=r["teamLabel"],
                position=position,
                is_tied=position is not None and ranks[position] > 1,
                rounds=rounds,
                total_strokes=r.get("totalStrokes"),
                total_to_par=r.get("totalScore"),
            )
        )
    return TeamLeaderboard(clippd_tournament_id=str(meta["tournamentId"]), counting_scores=counting, teams=teams)
