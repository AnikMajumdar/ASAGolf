"""SYNTHETIC data for analytics unit tests only.

Every value here is invented to exercise a calculation. Never load these records into a real database or
present them as results.
"""

from collections.abc import Iterable, Mapping
from datetime import date

from asa_golf.analytics.records import HoleResult, PlayerRoundRecord, TeamResultRecord, TeamRoundRecord

# Synthetic par-72 layout: par 3s on holes 3, 6, 12 and 16; par 5s on holes 2, 8, 13 and 18.
PAR_72 = (4, 5, 3, 4, 4, 3, 4, 5, 4, 4, 4, 3, 5, 4, 4, 3, 4, 5)
# Synthetic par-70 layout: par 3s on holes 3, 6, 12 and 16; par 5s on holes 13 and 18.
PAR_70 = (4, 4, 3, 4, 4, 3, 4, 4, 4, 4, 4, 3, 5, 4, 4, 3, 4, 5)
# Synthetic par-66 layout with no par 5.
PAR_66 = (4, 4, 3, 4, 4, 3, 4, 4, 3, 4, 4, 3, 4, 4, 3, 4, 4, 3)


def synthetic_round(
    player_id: int = 1,
    *,
    to_par: Mapping[int, int] | None = None,
    pars: tuple[int, ...] = PAR_72,
    starting_hole: int | None = 1,
    tournament_id: str = "SYN-T1",
    round_number: int = 1,
    season: str = "2024-25",
    start: date = date(2025, 3, 1),
    course_id: str = "SYN-C72",
    entry_type: str = "team",
    holes_played: Iterable[int] | None = None,
) -> PlayerRoundRecord:
    """A synthetic round: par on every hole except the offsets given in `to_par` (hole number -> strokes to par)."""
    offsets = to_par or {}
    played = set(holes_played) if holes_played is not None else set(range(1, 19))
    holes = tuple(
        HoleResult(hole_number=n, par=par, strokes=par + offsets.get(n, 0), yards=100 + n)
        for n, par in enumerate(pars, start=1) if n in played
    )
    return PlayerRoundRecord(
        player_id=player_id, player_name=f"Synthetic Player {player_id}", season=season, tournament_id=tournament_id,
        tournament_name=f"Synthetic Event {tournament_id}", tournament_start=start, round_number=round_number,
        course_id=course_id, course_name=f"Synthetic Course {course_id}", entry_type=entry_type,
        team_label="A" if entry_type == "team" else "IND", starting_hole=starting_hole, holes=holes,
    )


def synthetic_team(
    school_id: str,
    position: int | None,
    round_strokes: tuple[int, ...],
    *,
    tournament_id: str = "SYN-T1",
    tied: bool = False,
    counting: int = 4,
    par: int = 72,
    label: str = "A",
    season: str = "2024-25",
    start: date = date(2025, 3, 1),
) -> TeamResultRecord:
    """A synthetic team entry: to par per round is strokes minus counting scores times par."""
    rounds = tuple(TeamRoundRecord(round_number=i, strokes=s, to_par=s - counting * par)
                   for i, s in enumerate(round_strokes, start=1))
    return TeamResultRecord(
        tournament_id=tournament_id, tournament_name=f"Synthetic Event {tournament_id}", season=season,
        tournament_start=start, counting_scores=counting, school_id=school_id, school_name=f"Synthetic School {school_id}",
        team_label=label, position=position, is_tied=tied, rounds=rounds, total_strokes=sum(round_strokes),
        total_to_par=sum(r.to_par for r in rounds),
    )
