"""UC Davis team results and comparisons with the other schools in the same tournaments.

Competitor data is team level only: a school's position, team strokes and to-par per round. There are no
competitor player records anywhere in the engine.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date

from .records import UC_DAVIS_SCHOOL_ID, TeamResultRecord
from .statistics import Estimate, Result, clustered_mean


class RoundVsField(Result):
    round_number: int
    strokes: int | None
    to_par: int | None
    n_teams: int  # teams with a score for this round, including this one
    field_average: float | None  # mean strokes of the other teams with a score for this round
    strokes_vs_field: float | None
    round_rank: int | None  # 1 + number of teams with fewer strokes in this round


class FieldEntry(Result):
    school_id: str
    school_name: str
    team_label: str
    position: int | None
    is_tied: bool
    rounds_counted: int
    round_strokes: dict[int, int]
    total_strokes: int | None
    total_to_par: int | None
    is_focus_team: bool


class TeamTournamentResult(Result):
    tournament_id: str
    tournament_name: str
    season: str
    tournament_start: date
    school_id: str
    school_name: str
    team_label: str
    field_size: int
    position: int | None
    is_tied: bool
    finish_label: str | None  # e.g. "T11"
    finish_percentile: float | None  # 1.0 = won, 0.0 = last; (field size - position) / (field size - 1)
    teams_beaten: int | None
    rounds_counted: int
    total_strokes: int | None
    total_to_par: int | None
    strokes_behind_winner: int | None
    field_average_total: float | None  # other teams with the same number of rounds
    strokes_vs_field_total: float | None
    rounds: tuple[RoundVsField, ...]
    field: tuple[FieldEntry, ...]
    warnings: tuple[str, ...] = ()


class TeamSummary(Result):
    school_id: str
    n_tournaments: int
    wins: int
    top_three: int
    tournaments: tuple[TeamTournamentResult, ...]
    average_finish_percentile: Estimate
    average_round_to_par: Estimate
    average_round_vs_field: Estimate


def _by_tournament(entries: Iterable[TeamResultRecord]) -> dict[str, list[TeamResultRecord]]:
    groups: dict[str, list[TeamResultRecord]] = defaultdict(list)
    for e in entries:
        groups[e.tournament_id].append(e)
    return groups


def _pick(entries: Sequence[TeamResultRecord], school_id: str, team_label: str | None) -> TeamResultRecord | None:
    own = [e for e in entries if e.school_id == school_id]
    if team_label is not None:
        return next((e for e in own if e.team_label == team_label), None)
    if len(own) == 1:
        return own[0]
    return next((e for e in own if e.team_label == "A"), None)


def team_tournament_result(
    entries: Sequence[TeamResultRecord], *, school_id: str = UC_DAVIS_SCHOOL_ID, team_label: str | None = None
) -> TeamTournamentResult | None:
    """One team's result in one tournament compared with the rest of the field. None if it did not play."""
    if len({e.tournament_id for e in entries}) > 1:
        raise ValueError("entries must come from a single tournament")
    focus = _pick(entries, school_id, team_label)
    if focus is None:
        return None
    others = [e for e in entries if e is not focus]
    warnings: list[str] = []

    rounds = []
    for number in sorted({r.round_number for e in entries for r in e.rounds}):
        scored = [(e, r) for e in entries if (r := e.round_result(number)) is not None]
        own = focus.round_result(number)
        other_strokes = [r.strokes for e, r in scored if e is not focus]
        field_average = sum(other_strokes) / len(other_strokes) if other_strokes else None
        rounds.append(RoundVsField(
            round_number=number,
            strokes=own.strokes if own else None,
            to_par=own.to_par if own else None,
            n_teams=len(scored),
            field_average=field_average,
            strokes_vs_field=own.strokes - field_average if own and field_average is not None else None,
            round_rank=1 + sum(r.strokes < own.strokes for _, r in scored) if own else None,
        ))

    counted = len(focus.rounds)
    comparable = [e for e in others if len(e.rounds) == counted and e.total_strokes is not None]
    if len(comparable) < len(others):
        warnings.append(f"{len(others) - len(comparable)} other teams have a different number of rounds and are left out of total comparisons")
    totals = [e.total_strokes for e in comparable + [focus] if e.total_strokes is not None]
    comparable_totals = [e.total_strokes for e in comparable if e.total_strokes is not None]
    field_average_total = sum(comparable_totals) / len(comparable_totals) if comparable_totals else None
    placed = [e.position for e in entries if e.position is not None]
    field_size = len(entries)
    return TeamTournamentResult(
        tournament_id=focus.tournament_id,
        tournament_name=focus.tournament_name,
        season=focus.season,
        tournament_start=focus.tournament_start,
        school_id=focus.school_id,
        school_name=focus.school_name,
        team_label=focus.team_label,
        field_size=field_size,
        position=focus.position,
        is_tied=focus.is_tied,
        finish_label=None if focus.position is None else f"{'T' if focus.is_tied else ''}{focus.position}",
        finish_percentile=(field_size - focus.position) / (field_size - 1) if focus.position is not None and field_size > 1 else None,
        teams_beaten=sum(p > focus.position for p in placed) if focus.position is not None else None,
        rounds_counted=counted,
        total_strokes=focus.total_strokes,
        total_to_par=focus.total_to_par,
        strokes_behind_winner=focus.total_strokes - min(totals) if focus.total_strokes is not None and totals else None,
        field_average_total=field_average_total,
        strokes_vs_field_total=(focus.total_strokes - field_average_total
                                if focus.total_strokes is not None and field_average_total is not None else None),
        rounds=tuple(rounds),
        field=tuple(FieldEntry(
            school_id=e.school_id, school_name=e.school_name, team_label=e.team_label, position=e.position,
            is_tied=e.is_tied, rounds_counted=len(e.rounds), round_strokes={r.round_number: r.strokes for r in e.rounds},
            total_strokes=e.total_strokes, total_to_par=e.total_to_par, is_focus_team=e is focus,
        ) for e in sorted(entries, key=lambda e: (e.position is None, e.position or 0, e.school_name, e.team_label))),
        warnings=tuple(warnings),
    )


def team_summary(
    entries: Iterable[TeamResultRecord],
    *,
    school_id: str = UC_DAVIS_SCHOOL_ID,
    seasons: Iterable[str] | None = None,
) -> TeamSummary:
    """The team's results across tournaments, in date order. Tournaments are the independent units."""
    wanted = set(seasons) if seasons is not None else None
    results = []
    for group in _by_tournament(e for e in entries if wanted is None or e.season in wanted).values():
        result = team_tournament_result(group, school_id=school_id)
        if result is not None:
            results.append(result)
    results.sort(key=lambda r: (r.tournament_start, r.tournament_id))
    return TeamSummary(
        school_id=school_id,
        n_tournaments=len(results),
        wins=sum(r.position == 1 for r in results),
        top_three=sum(r.position is not None and r.position <= 3 for r in results),
        tournaments=tuple(results),
        average_finish_percentile=clustered_mean(
            ((r.tournament_id, r.finish_percentile) for r in results if r.finish_percentile is not None), bounds=(0.0, 1.0)
        ),
        average_round_to_par=clustered_mean(
            (r.tournament_id, rnd.to_par) for r in results for rnd in r.rounds if rnd.to_par is not None
        ),
        average_round_vs_field=clustered_mean(
            (r.tournament_id, rnd.strokes_vs_field) for r in results for rnd in r.rounds if rnd.strokes_vs_field is not None
        ),
    )


def field_average_per_counting_score(
    entries: Iterable[TeamResultRecord], *, exclude_school_id: str | None = None
) -> dict[tuple[str, int], float]:
    """Average counting score per player for each (tournament, round): team strokes / counting scores.

    This is a team-level proxy for how hard a round played. Because only each team's best scores count, it
    sits below the average of all players' scores. Pass `exclude_school_id` to leave a school out, so that a
    UC Davis player is compared with the other schools rather than with a field that includes her own team.
    """
    sums: dict[tuple[str, int], list[float]] = defaultdict(list)
    for e in entries:
        if e.counting_scores and e.school_id != exclude_school_id:
            for r in e.rounds:
                sums[(e.tournament_id, r.round_number)].append(r.strokes / e.counting_scores)
    return {key: sum(values) / len(values) for key, values in sums.items()}
