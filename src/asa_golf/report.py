"""Run the analytics engine on the database and print a report.

    uv run --env-file .env python -m asa_golf.report --season 2024-25
    uv run --env-file .env python -m asa_golf.report --season 2024-25 --player "Vani Karimanal" --format json

The database is only read: on PostgreSQL the session runs in a read-only transaction.
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from .analytics import (
    UC_DAVIS_SCHOOL_ID,
    HoleRanking,
    HoleStats,
    PlayerComparison,
    PlayerTrend,
    ScoringBreakdown,
    SegmentAnalysis,
    TeamSummary,
    compare_players,
    field_average_per_counting_score,
    hole_stats,
    player_trend,
    rank_holes,
    scoring_by_par_type,
    segment_analysis,
    team_summary,
)
from .analytics.statistics import Estimate, PairedComparison, Proportion, Result
from .ingest import make_engine
from .queries import load_player_rounds, load_team_results


class DataScope(Result):
    seasons: tuple[str, ...] | None
    n_tournaments: int
    n_players: int
    n_rounds: int
    n_holes: int
    n_team_results: int


class AnalyticsReport(Result):
    scope: DataScope
    team: TeamSummary
    team_scoring: ScoringBreakdown
    segments: SegmentAnalysis
    holes: tuple[HoleStats, ...]
    hole_rankings: tuple[HoleRanking, ...]
    players: PlayerComparison
    player_trends: tuple[PlayerTrend, ...]


def build_report(
    session: Session,
    *,
    seasons: Sequence[str] | None = None,
    player_names: Sequence[str] | None = None,
    min_hole_scores: int = 5,
) -> AnalyticsReport:
    rounds = load_player_rounds(session, seasons=seasons)
    teams = load_team_results(session, seasons=seasons)
    names = {r.player_name: r.player_id for r in rounds}
    if player_names:
        unknown = sorted(set(player_names) - set(names))
        if unknown:
            raise ValueError(f"no rounds for {', '.join(unknown)} in the selected seasons")
        selected = [names[n] for n in player_names]
    else:
        selected = [names[n] for n in sorted(names)]
    field = field_average_per_counting_score(teams, exclude_school_id=UC_DAVIS_SCHOOL_ID)
    holes = hole_stats(rounds)
    return AnalyticsReport(
        scope=DataScope(
            seasons=tuple(seasons) if seasons else None,
            n_tournaments=len({r.tournament_id for r in rounds} | {t.tournament_id for t in teams}),
            n_players=len(names),
            n_rounds=len(rounds),
            n_holes=sum(len(r.holes) for r in rounds),
            n_team_results=len(teams),
        ),
        team=team_summary(teams),
        team_scoring=scoring_by_par_type(rounds),
        segments=segment_analysis(rounds),
        holes=tuple(holes),
        hole_rankings=tuple(rank_holes(holes, min_scores=min_hole_scores)),
        players=compare_players(rounds),
        player_trends=tuple(player_trend(rounds, pid, field_averages=field) for pid in selected),
    )


# --- Text rendering ----------------------------------------------------------------------------------------

def _num(value: float | None, digits: int = 2, signed: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:+.{digits}f}" if signed else f"{value:.{digits}f}"


def _estimate(est: Estimate, digits: int = 2, signed: bool = True) -> str:
    if est.mean is None:
        return "no data"
    interval = f"95% CI {_num(est.ci.low, digits, signed)} to {_num(est.ci.high, digits, signed)}" if est.ci else "no interval"
    return f"{_num(est.mean, digits, signed)} ({interval}; n={est.n}, {est.n_clusters} clusters)"


def _mean_ci(est: Estimate, digits: int = 3) -> str:
    if est.mean is None:
        return "no data"
    if est.ci is None:
        return f"{_num(est.mean, digits, True)} (no interval)"
    return f"{_num(est.mean, digits, True)} ({_num(est.ci.low, digits, True)} to {_num(est.ci.high, digits, True)})"


def _notes(*estimates: Estimate) -> list[str]:
    seen = dict.fromkeys(w for est in estimates for w in est.warnings)
    return [f"Note: {w}." for w in seen]


def _pct(p: Proportion) -> str:
    return "-" if p.value is None else f"{100 * p.value:.1f}%"


def _paired(c: PairedComparison) -> str:
    d = c.difference
    if d.mean is None:
        return f"{c.description}: no data"
    p = f", p={c.p_value:.3f}" if c.p_value is not None else ""
    dz = f", dz={c.effect_size_dz:+.2f}" if c.effect_size_dz is not None else ""
    return f"{c.description}: {_estimate(d)}{dz}{p}"


def _team_section(team: TeamSummary) -> list[str]:
    lines = ["TEAM RESULTS (UC Davis)", f"{'Start':10}  {'Tournament':42} {'Finish':>6} {'Field':>5} {'Score':>5} {'To par':>6} "
             f"{'vs field':>8}  Rounds: strokes (vs other teams' average)"]
    for t in team.tournaments:
        rounds = ", ".join(f"R{r.round_number} {r.strokes} ({_num(r.strokes_vs_field, 1, True)})" for r in t.rounds)
        lines.append(f"{t.tournament_start!s:10}  {t.tournament_name[:42]:42} {t.finish_label or '-':>6} {t.field_size:>5} "
                     f"{t.total_strokes or '-':>5} {_num(t.total_to_par, 0, True):>6} {_num(t.strokes_vs_field_total, 1, True):>8}  {rounds}")
    lines += [
        f"Wins: {team.wins}; top three: {team.top_three} of {team.n_tournaments} tournaments.",
        f"Finish percentile (1 = won, 0 = last): {_estimate(team.average_finish_percentile, signed=False)}",
        f"Team round to par: {_estimate(team.average_round_to_par, 1)}",
        f"Team round vs other teams' average: {_estimate(team.average_round_vs_field, 1)}",
        *_notes(team.average_finish_percentile, team.average_round_to_par, team.average_round_vs_field),
    ]
    return lines


def _scoring_section(title: str, s: ScoringBreakdown) -> list[str]:
    lines = [f"{title} (intervals clustered by {s.cluster_level})",
             f"{'Par':>4} {'Holes':>6} {'Avg strokes':>11}  {'Avg to par (95% CI)':40} {'Eagle+':>7} {'Birdie':>7} {'Par':>7} {'Bogey':>7} {'Dbl+':>7}"]
    for p in (*s.by_par, s.overall):
        rates = " ".join(f"{_pct(p.score_types[k]):>7}" for k in ("eagle_or_better", "birdie", "par", "bogey", "double_bogey_or_worse"))
        lines.append(f"{p.par or 'all':>4} {p.n_holes:>6} {_num(p.average_strokes.mean, 2):>11}  {_mean_ci(p.average_to_par):40} {rates}")
    return lines


def _segment_section(seg: SegmentAnalysis) -> list[str]:
    lines = ["START VS FINISH (holes in the order played; to par per hole)",
             f"Rounds used: {seg.n_rounds_used} from {seg.n_players} players; starting holes {seg.starting_holes}; "
             f"excluded {seg.excluded_rounds or 'none'}"]
    for s in seg.segments:
        lines.append(f"  {s.segment:14} {_estimate(s.average_to_par_per_hole, 3)}; strokes/hole {_num(s.average_strokes_per_hole.mean)}; "
                     f"par/hole {_num(s.average_par_per_hole)}")
    for c in (seg.finish_minus_start, seg.start_minus_middle, seg.finish_minus_middle):
        lines.append(f"  {_paired(c)}")
        lines.append(f"    one value per player: {_estimate(c.cluster_means, 3)}")
    w = seg.finish_minus_start_within_hole
    if w.estimate is None:
        within = f"not measurable ({'; '.join(w.warnings)})"
    else:
        interval = f"95% CI {_num(w.ci.low, 3, True)} to {_num(w.ci.high, 3, True)}" if w.ci else "no interval"
        within = f"{_num(w.estimate, 3, True)} ({interval}; n={w.n}, {w.n_clusters} clusters)"
    lines.append(f"  same hole played in the final three vs the first three, net of hole and player effects: {within}; "
                 f"holes played in both positions: {seg.holes_played_first_and_last} ({seg.scores_on_those_holes} scores)")
    return lines


def _holes_section(rankings: Sequence[HoleRanking]) -> list[str]:
    lines = ["HOLE BY HOLE (by average score to par)"]
    for r in rankings:
        describe = lambda h: f"#{h.hole_number} par {h.par} {_num(h.average_to_par.mean, 2, True)} (n={h.n_scores}, sd {_num(h.to_par_sd)})"
        lines.append(f"  {r.course_name} [{r.course_id}]")
        lines.append(f"    best:  {'; '.join(describe(h) for h in r.best) or '-'}")
        lines.append(f"    worst: {'; '.join(describe(h) for h in r.worst) or '-'}")
        if r.not_ranked:
            lines.append(f"    not ranked (fewer than {r.min_scores} scores): holes {list(r.not_ranked)}")
    return lines


def _players_section(players: PlayerComparison, trends: Sequence[PlayerTrend]) -> list[str]:
    lines = ["PLAYERS (complete rounds)", f"{'Player':22} {'Rounds':>6} {'Scoring avg':>11} {'Avg to par':>10} {'SD to par':>9}"]
    for p in players.players:
        lines.append(f"{p.player_name:22} {p.n_rounds:>6} {_num(p.scoring_average.mean):>11} "
                     f"{_num(p.average_to_par.mean, 2, True):>10} {_num(p.to_par_sd.sd):>9}")
    lines.append(f"Share of round-score variance between players (ICC): {_num(players.between_player_share)}")
    for t in trends:
        lines.append(f"  {t.player_name}: scoring average {_estimate(t.scoring_average, signed=False)}; "
                     f"vs field (team-score proxy) {_num(t.average_strokes_vs_field.mean, 2, True)}; trend {t.to_par_trend.status}")
        for c in t.tournaments:
            lines.append(f"    {c.tournament_start!s} {c.tournament_name[:40]:40} rounds {c.n_rounds} avg {_num(c.scoring_average.mean)} "
                         f"to par {_num(c.average_to_par.mean, 2, True)} (vs own average {_num(c.vs_player_average_to_par, 2, True)})")
    return lines


def render_text(report: AnalyticsReport) -> str:
    s = report.scope
    lines = [
        f"ASA Golf analytics - seasons: {', '.join(s.seasons) if s.seasons else 'all'}",
        f"Data: {s.n_tournaments} tournaments, {s.n_players} players, {s.n_rounds} rounds, {s.n_holes} hole scores, "
        f"{s.n_team_results} team results",
        "",
        *_team_section(report.team),
        "",
        *_scoring_section("UC DAVIS SCORING BY PAR TYPE", report.team_scoring),
        "",
        *_segment_section(report.segments),
        "",
        *_holes_section(report.hole_rankings),
        "",
        *_players_section(report.players, report.player_trends),
    ]
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the analytics engine on the database and print a report.")
    parser.add_argument("--season", action="append", help="season label such as 2024-25; repeat for several (default: all)")
    parser.add_argument("--player", action="append", help="limit player trends to this player's full name; repeatable")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--output", type=Path, help="write to this file instead of standard output")
    args = parser.parse_args(argv)

    engine = make_engine()
    with Session(engine) as session:
        if engine.dialect.name == "postgresql":
            session.execute(text("SET TRANSACTION READ ONLY"))
        report = build_report(session, seasons=args.season, player_names=args.player)
    output = report.model_dump_json(indent=2) if args.format == "json" else render_text(report)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    else:
        print(output)


if __name__ == "__main__":
    main()
