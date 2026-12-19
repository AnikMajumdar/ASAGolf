from datetime import date

from asa_golf.analytics import RoundTotalRecord, round_total_summary


def round_total(event: str, strokes: int, par: int | None = 72, round_number: int = 1) -> RoundTotalRecord:
    # SYNTHETIC round totals for one player.
    return RoundTotalRecord(player_id=1, player_name="Synthetic Player 1", season="2021-22", event_id=event,
                            event_name=f"Synthetic Event {event}", event_start=date(2021, 10, 1), round_number=round_number,
                            strokes=strokes, par=par)


def test_each_event_is_one_cluster_and_an_interval_needs_three_events():
    two_events = [round_total("a", 70), round_total("a", 74, round_number=2), round_total("b", 78)]
    summary = round_total_summary(two_events)
    assert (summary.n_events, summary.n_rounds, summary.scoring_average.n_clusters) == (2, 3, 2)
    assert summary.scoring_average.mean == 74.0 and summary.scoring_average.ci is None
    assert summary.scoring_average.status == "insufficient"

    three = round_total_summary([*two_events, round_total("c", 76)])
    assert three.scoring_average.n_clusters == 3 and three.scoring_average.ci is not None


def test_rounds_without_a_par_are_left_out_of_the_average_to_par():
    summary = round_total_summary([round_total("a", 75), round_total("b", 80, par=None)])
    assert summary.average_to_par.mean == 3.0 and summary.n_rounds_with_par == 1
    assert any("without a usable par" in w for w in summary.warnings)
    assert round_total_summary([]).scoring_average.status == "no_data"
