from datetime import date

import pytest

from asa_golf.analytics.records import UC_DAVIS_SCHOOL_ID
from asa_golf.analytics.team import (
    FieldEntry,
    field_average_per_counting_score,
    team_summary,
    team_tournament_result,
)
from synthetic_rounds import synthetic_team


def _field():
    # SYNTHETIC: four teams in a three-round event; UC Davis ties for second.
    return [
        synthetic_team("1001", 1, (280, 285, 290)),
        synthetic_team(UC_DAVIS_SCHOOL_ID, 2, (290, 290, 290), tied=True),
        synthetic_team("1002", 2, (295, 285, 290), tied=True),
        synthetic_team("1003", 4, (300, 300, 300)),
    ]


def test_tournament_result_compares_uc_davis_with_the_field():
    result = team_tournament_result(_field())
    assert (result.field_size, result.position, result.finish_label, result.teams_beaten) == (4, 2, "T2", 1)
    assert result.finish_percentile == pytest.approx(2 / 3)
    assert (result.total_strokes, result.total_to_par, result.strokes_behind_winner) == (870, 6, 15)
    assert result.field_average_total == pytest.approx(875.0)
    assert result.strokes_vs_field_total == pytest.approx(-5.0)
    first, second = result.rounds[0], result.rounds[1]
    assert first.field_average == pytest.approx((280 + 295 + 300) / 3) and first.round_rank == 2
    assert second.round_rank == 3 and second.n_teams == 4
    assert result.field[0].school_id == "1001" and sum(e.is_focus_team for e in result.field) == 1


def test_competitors_are_only_described_at_team_level():
    assert not {"player_id", "player_name", "playerName"} & set(FieldEntry.model_fields)


def test_teams_with_a_different_number_of_rounds_are_left_out_of_totals():
    entries = _field() + [synthetic_team("1004", None, (310,))]  # withdrew after one round
    result = team_tournament_result(entries)
    assert result.field_size == 5 and result.field_average_total == pytest.approx(875.0)
    assert any("different number of rounds" in w for w in result.warnings)
    assert (result.rounds[0].n_teams, result.rounds[1].n_teams) == (5, 4)
    assert result.field[-1].position is None


def test_cancelled_round_compares_only_rounds_that_were_played():
    entries = [synthetic_team(UC_DAVIS_SCHOOL_ID, 1, (286, 302)), synthetic_team("1001", 2, (290, 300))]
    result = team_tournament_result(entries)
    assert [r.round_number for r in result.rounds] == [1, 2] and result.rounds_counted == 2
    assert result.strokes_vs_field_total == pytest.approx(588 - 590)


def test_a_school_that_did_not_play_has_no_result():
    assert team_tournament_result([synthetic_team("1001", 1, (280,))]) is None
    with pytest.raises(ValueError):
        team_tournament_result(_field() + [synthetic_team("1001", 1, (280,), tournament_id="SYN-T2")])


def test_the_a_team_is_used_when_a_school_enters_two_teams():
    entries = _field() + [synthetic_team(UC_DAVIS_SCHOOL_ID, 5, (301, 301, 301), label="B")]
    assert team_tournament_result(entries).team_label == "A"
    assert team_tournament_result(entries, team_label="B").total_strokes == 903


def test_summary_across_tournaments_uses_tournaments_as_units():
    later = [synthetic_team(UC_DAVIS_SCHOOL_ID, 1, (280, 280, 280), tournament_id="SYN-T2", start=date(2025, 4, 1)),
             synthetic_team("1001", 2, (290, 290, 290), tournament_id="SYN-T2", start=date(2025, 4, 1))]
    summary = team_summary(later + _field())
    assert (summary.n_tournaments, summary.wins, summary.top_three) == (2, 1, 2)
    assert [t.tournament_id for t in summary.tournaments] == ["SYN-T1", "SYN-T2"]
    assert summary.average_finish_percentile.mean == pytest.approx((2 / 3 + 1.0) / 2)
    assert (summary.average_round_to_par.n, summary.average_round_to_par.n_clusters) == (6, 2)
    empty = team_summary(later + _field(), seasons=["2022-23"])
    assert empty.n_tournaments == 0 and empty.average_round_to_par.status == "no_data"


def test_field_average_per_counting_score():
    averages = field_average_per_counting_score(_field())
    assert averages[("SYN-T1", 1)] == pytest.approx((280 + 290 + 295 + 300) / 4 / 4)
    assert len(averages) == 3
    others = field_average_per_counting_score(_field(), exclude_school_id=UC_DAVIS_SCHOOL_ID)
    assert others[("SYN-T1", 1)] == pytest.approx((280 + 295 + 300) / 3 / 4)
