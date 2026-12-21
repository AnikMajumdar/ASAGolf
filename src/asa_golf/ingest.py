import argparse
import hashlib
import os
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .clippd import has_team_results, parse_team_results, parse_tournament, read_board, source_url
from .loads import LoadOutcome, run_load
from .models import (
    Course,
    HoleScore,
    HolePar,
    Player,
    RosterMembership,
    RoundScore,
    SchoolTeam,
    Season,
    SourceDocument,
    TeamResult,
    TeamRoundResult,
    Tournament,
    TournamentRound,
)
from .schemas import AliasRegistry, RosterFile, RosterPlayer, TeamLeaderboard, TournamentData

TEAM_GENDER = "Women"
TEAM_SCHOOL = "UC Davis"


def season_for(start: date) -> tuple[int, str]:
    """Golf seasons run August to July; the label is named by its starting year."""
    start_year = start.year if start.month >= 8 else start.year - 1
    return start_year, f"{start_year}-{str(start_year + 1)[-2:]}"


ALIAS_FILE_NAME = "aliases.json"


def load_aliases(path: Path) -> AliasRegistry:
    return AliasRegistry.model_validate_json(Path(path).read_text(encoding="utf-8"))


def load_roster(path: Path, aliases: AliasRegistry | None = None) -> RosterFile:
    """Load a season roster and attach every source spelling from the alias registry.

    The registry is read from `aliases.json` next to the roster file unless one is passed in, so aliases are
    kept in one place instead of in every season's file. A roster entry must use the canonical name, and its
    printed official name must resolve to that same player, so no duplicate identity can be created.
    """
    path = Path(path)
    roster = RosterFile.model_validate_json(path.read_text(encoding="utf-8"))
    if aliases is None:
        registry_path = path.parent / ALIAS_FILE_NAME
        aliases = load_aliases(registry_path) if registry_path.exists() else AliasRegistry(players=[])
    for player in roster.players:
        if aliases.canonical(player.full_name) != player.full_name:
            raise ValueError(f"{roster.season}: {player.full_name!r} is an alias; use {aliases.canonical(player.full_name)!r}")
        if player.official_name and aliases.canonical(player.official_name) != player.full_name:
            raise ValueError(f"{roster.season}: official name {player.official_name!r} does not resolve to {player.full_name!r}")
        spellings = [*player.clippd_names, *aliases.aliases_for(player.full_name)]
        if player.official_name:
            spellings.append(player.official_name)
        player.clippd_names = list(dict.fromkeys(spellings))
    return roster


def match_roster(clippd_name: str, roster: RosterFile) -> RosterPlayer | None:
    for player in roster.players:
        if clippd_name in player.clippd_names or clippd_name == player.full_name:
            return player
    return None


def _get_or_create_season(session: Session, start_year: int, label: str) -> Season:
    season = session.scalar(select(Season).where(Season.start_year == start_year))
    if season is None:
        season = Season(start_year=start_year, label=label)
        session.add(season)
        session.flush()
    return season


def _get_or_create_course(session: Session, course_id: str, name: str) -> Course:
    course = session.scalar(select(Course).where(Course.clippd_course_id == course_id))
    if course is None:
        course = Course(clippd_course_id=course_id, name=name)
        session.add(course)
        session.flush()
    return course


def _get_or_create_school_team(session: Session, clippd_school_id: str, name: str) -> SchoolTeam:
    school = session.scalar(select(SchoolTeam).where(SchoolTeam.clippd_school_id == clippd_school_id))
    if school is None:
        school = SchoolTeam(clippd_school_id=clippd_school_id, name=name)
        session.add(school)
        session.flush()
    return school


def register_source(session: Session, path: Path, board: dict) -> SourceDocument:
    """Record the raw file rows are ingested from. Identical content is registered once."""
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    document = session.scalar(select(SourceDocument).where(SourceDocument.sha256 == digest))
    if document is None:
        document = SourceDocument(source="clippd", url=source_url(board), raw_path=Path(path).as_posix(), sha256=digest)
        session.add(document)
        session.flush()
    return document


def _find_tournament(session: Session, data: TournamentData) -> Tournament | None:
    return session.scalar(select(Tournament).where(Tournament.clippd_tournament_id == data.clippd_tournament_id))


def ingest_tournament(
    session: Session, data: TournamentData, roster: RosterFile, source: SourceDocument | None = None
) -> dict[str, int]:
    if data.gender != TEAM_GENDER:
        raise ValueError(f"{data.name} is '{data.gender}', but only women's events are in scope")

    start_year, label = season_for(data.start_date)
    if label != roster.season:
        raise ValueError(f"{data.name} is in season {label}, but roster file is {roster.season}")

    season = _get_or_create_season(session, start_year, label)

    tournament = _find_tournament(session, data)
    if tournament is None:
        tournament = Tournament(clippd_tournament_id=data.clippd_tournament_id, season_id=season.id)
        session.add(tournament)
    tournament.season_id = season.id
    tournament.name = data.name
    tournament.venue = data.venue
    tournament.start_date = data.start_date
    tournament.end_date = data.end_date
    tournament.is_complete = data.is_complete
    tournament.team_counting_scores = data.team_counting_scores
    if source is not None:
        tournament.source_document_id = source.id
    session.flush()

    # Re-running a tournament replaces its rows, so ingestion is idempotent.
    # Children are deleted explicitly so this also holds where FK cascades are not enforced (e.g. SQLite).
    # Rounds are updated in place instead, so team results that reference them are kept.
    round_numbers = [c.round_number for c in data.courses]
    score_ids = select(RoundScore.id).where(RoundScore.tournament_id == tournament.id)
    session.execute(delete(HoleScore).where(HoleScore.round_score_id.in_(score_ids)))
    session.execute(delete(RoundScore).where(RoundScore.tournament_id == tournament.id))
    session.execute(delete(HolePar).where(HolePar.tournament_id == tournament.id))
    session.execute(
        delete(TeamRoundResult).where(
            TeamRoundResult.tournament_id == tournament.id, TeamRoundResult.round_number.not_in(round_numbers)
        )
    )
    session.execute(
        delete(TournamentRound).where(
            TournamentRound.tournament_id == tournament.id, TournamentRound.round_number.not_in(round_numbers)
        )
    )
    session.flush()

    for course_round in data.courses:
        course = _get_or_create_course(session, course_round.course_id, course_round.course_name)
        tr = session.get(TournamentRound, (tournament.id, course_round.round_number))
        if tr is None:
            tr = TournamentRound(tournament_id=tournament.id, round_number=course_round.round_number)
            session.add(tr)
        else:
            session.expire(tr, ["holes"])  # its hole rows were deleted above
        tr.course_id = course.id
        tr.total_par = course_round.total_par
        tr.total_yards = course_round.total_yards
        tr.status = course_round.status
        tr.holes = [
            HolePar(
                round_number=course_round.round_number,
                hole_number=h + 1,
                par=course_round.pars[h],
                yards=course_round.yards[h],
            )
            for h in range(len(course_round.pars))
        ]
    session.flush()

    counts = {"players": 0, "rounds": 0, "holes": 0, "excluded": len(data.excluded)}
    for result in data.players:
        if result.school_name != TEAM_SCHOOL:
            continue
        roster_player = match_roster(result.player_name, roster)
        if roster_player is None:
            raise ValueError(f"{result.player_name} is not on the {roster.season} roster")

        player = session.scalar(select(Player).where(Player.full_name == roster_player.full_name))
        if player is None:
            player = Player(full_name=roster_player.full_name)
            session.add(player)
        if player.clippd_player_id is None:
            player.clippd_player_id = result.clippd_player_id
        session.flush()

        if session.get(RosterMembership, (player.id, season.id)) is None:
            session.add(RosterMembership(player_id=player.id, season_id=season.id, source_url=roster.source_url))

        counts["players"] += 1
        for rnd in result.rounds:
            score = RoundScore(
                tournament_id=tournament.id,
                player_id=player.id,
                round_number=rnd.round_number,
                total_strokes=rnd.total_strokes,
                entry_type=result.entry_type,
                team_label=result.team_label,
                starting_hole=rnd.starting_hole,
            )
            score.holes = [
                HoleScore(hole_number=h + 1, strokes=strokes) for h, strokes in enumerate(rnd.strokes)
            ]
            session.add(score)
            counts["rounds"] += 1
            counts["holes"] += len(rnd.strokes)
    session.flush()
    return counts


def check_team_scores(data: TournamentData, teams: TeamLeaderboard) -> None:
    """Each UC Davis team round must equal the sum of the best counting scores of its lineup."""
    n = teams.counting_scores
    for team in teams.teams:
        if team.school_name != TEAM_SCHOOL:
            continue
        lineup = [p for p in data.players if p.entry_type == "team" and p.team_label == team.team_label]
        for team_round in team.rounds:
            scores = sorted(
                r.total_strokes for p in lineup for r in p.rounds if r.round_number == team_round.round_number
            )
            if len(scores) < n or sum(scores[:n]) != team_round.strokes:
                raise ValueError(
                    f"{data.name} round {team_round.round_number}: {TEAM_SCHOOL} team score {team_round.strokes} "
                    f"does not match the best {n} of its lineup scores {scores}"
                )


def ingest_team_results(
    session: Session, data: TournamentData, teams: TeamLeaderboard, source: SourceDocument
) -> dict[str, int]:
    if teams.clippd_tournament_id != data.clippd_tournament_id:
        raise ValueError("team leaderboard and tournament data are from different tournaments")
    if data.is_complete is not True:
        raise ValueError(f"{data.name} is not complete, so its team results are not final")
    tournament = _find_tournament(session, data)
    if tournament is None:
        raise ValueError(f"{data.name} must be ingested before its team results")
    played = {c.round_number for c in data.courses if c.status == "ACTIVE"}
    for team in teams.teams:
        if any(r.round_number not in played for r in team.rounds):
            raise ValueError(f"{data.name}: {team.school_name} has a score for a round that was not played")
    check_team_scores(data, teams)

    # Team rows are matched on their natural key (school, team label) and updated in place, so re-running is
    # idempotent and a team result keeps its id. Round rows are replaced, and teams no longer listed are removed.
    existing = {
        (r.school_team_id, r.team_label): r
        for r in session.scalars(select(TeamResult).where(TeamResult.tournament_id == tournament.id))
    }
    session.execute(delete(TeamRoundResult).where(TeamRoundResult.tournament_id == tournament.id))
    session.flush()

    counts = {"teams": 0, "team_rounds": 0}
    seen = set()
    for team in teams.teams:
        school = _get_or_create_school_team(session, team.clippd_school_id, team.school_name)
        key = (school.id, team.team_label)
        seen.add(key)
        result = existing.get(key)
        if result is None:
            result = TeamResult(tournament_id=tournament.id, school_team_id=school.id, team_label=team.team_label)
            session.add(result)
        result.school_name_reported = team.school_name
        result.position = team.position
        result.is_tied = team.is_tied
        result.rounds_counted = len(team.rounds)
        result.total_strokes = team.total_strokes
        result.total_to_par = team.total_to_par
        result.source_document_id = source.id
        session.flush()
        session.add_all(
            TeamRoundResult(
                team_result_id=result.id,
                tournament_id=tournament.id,
                round_number=r.round_number,
                strokes=r.strokes,
                to_par=r.to_par,
            )
            for r in team.rounds
        )
        counts["teams"] += 1
        counts["team_rounds"] += len(team.rounds)
    for key, stale in existing.items():
        if key not in seen:
            session.delete(stale)
    session.flush()
    return counts


def backfill_round_details(
    session: Session, data: TournamentData, roster: RosterFile, source: SourceDocument
) -> dict[str, int]:
    """Fill columns added after a tournament was first loaded. Rows are updated in place; nothing is deleted."""
    tournament = _find_tournament(session, data)
    if tournament is None:
        raise ValueError(f"{data.name} has not been loaded")
    tournament.is_complete = data.is_complete
    tournament.team_counting_scores = data.team_counting_scores
    if tournament.source_document_id is None:
        tournament.source_document_id = source.id
    for course_round in data.courses:
        tr = session.get(TournamentRound, (tournament.id, course_round.round_number))
        if tr is None:
            raise ValueError(f"{data.name}: round {course_round.round_number} has not been loaded")
        tr.status = course_round.status

    updated = 0
    for result in data.players:
        roster_player = match_roster(result.player_name, roster)
        if roster_player is None:
            raise ValueError(f"{result.player_name} is not on the {roster.season} roster")
        player = session.scalar(select(Player).where(Player.full_name == roster_player.full_name))
        for rnd in result.rounds:
            score = None
            if player is not None:
                score = session.scalar(
                    select(RoundScore).where(
                        RoundScore.tournament_id == tournament.id,
                        RoundScore.player_id == player.id,
                        RoundScore.round_number == rnd.round_number,
                    )
                )
            if score is None or score.total_strokes != rnd.total_strokes:
                raise ValueError(f"{data.name}: stored round {rnd.round_number} of {result.player_name} differs from the source")
            score.entry_type = result.entry_type
            score.team_label = result.team_label
            score.starting_hole = rnd.starting_hole
            updated += 1
    stored = session.scalar(select(func.count(RoundScore.id)).where(RoundScore.tournament_id == tournament.id))
    if stored != updated:
        raise ValueError(f"{data.name}: {stored} rounds are stored but the source has {updated}")
    session.flush()
    return {"rounds_updated": updated}


def make_engine(url: str | None = None) -> Engine:
    return create_engine(url or os.environ["DATABASE_URL"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Load Clippd women's tournament HTML into the database.")
    parser.add_argument("--roster", type=Path, required=True, help="Roster JSON, e.g. data/roster/*.json")
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="Fill new columns on rounds that are already loaded, and add team results; deletes no rounds",
    )
    parser.add_argument(
        "files", nargs="+", type=Path, help="Saved Clippd tournament pages (the team view also has team results)"
    )
    args = parser.parse_args()

    roster = load_roster(args.roster)

    def work(session: Session) -> LoadOutcome:
        detail = []
        for path in args.files:
            board = read_board(path)
            data = parse_tournament(board)
            source = register_source(session, path, board)
            if args.backfill:
                counts = backfill_round_details(session, data, roster, source)
            else:
                counts = ingest_tournament(session, data, roster, source)
            if has_team_results(board):
                counts |= ingest_team_results(session, data, parse_team_results(board), source)
            print(f"{data.name}: {counts}")
            detail.append({"source": Path(path).name, "sha256": source.sha256,
                           "tournament_id": data.clippd_tournament_id, "counts": counts})
        return LoadOutcome(sources_total=len(args.files), sources_loaded=len(detail), detail=detail)

    result = run_load(make_engine(), "clippd_backfill" if args.backfill else "clippd", work)
    print(f"load {result.load_id}: {result.status}; data {'changed' if result.changed else 'unchanged'}")


if __name__ == "__main__":
    main()
