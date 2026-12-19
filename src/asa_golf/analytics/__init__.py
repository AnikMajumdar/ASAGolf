"""Analytics engine for UC Davis women's golf.

Pure calculations on plain records: no database access, no web or frontend code. Build the input records
with `asa_golf.queries` (from the database) or directly (in tests), then call the functions below.
"""

from .holes import HoleRanking, HoleStats, hole_stats, rank_holes
from .player_trends import PlayerComparison, PlayerTrend, compare_players, player_trend
from .records import (
    UC_DAVIS_SCHOOL_ID,
    HoleResult,
    PlayerRoundRecord,
    TeamResultRecord,
    TeamRoundRecord,
    filter_rounds,
)
from .round_totals import RoundTotalRecord, RoundTotalSummary, round_total_summary
from .scoring import ParTypeScoring, ScoringBreakdown, scoring_by_par_type
from .segments import SegmentAnalysis, segment_analysis
from .team import TeamSummary, TeamTournamentResult, field_average_per_counting_score, team_summary, team_tournament_result

__all__ = [
    "UC_DAVIS_SCHOOL_ID",
    "HoleRanking",
    "HoleResult",
    "HoleStats",
    "ParTypeScoring",
    "PlayerComparison",
    "PlayerRoundRecord",
    "PlayerTrend",
    "RoundTotalRecord",
    "RoundTotalSummary",
    "ScoringBreakdown",
    "SegmentAnalysis",
    "TeamResultRecord",
    "TeamRoundRecord",
    "TeamSummary",
    "TeamTournamentResult",
    "compare_players",
    "field_average_per_counting_score",
    "filter_rounds",
    "hole_stats",
    "player_trend",
    "rank_holes",
    "round_total_summary",
    "scoring_by_par_type",
    "segment_analysis",
    "team_summary",
    "team_tournament_result",
]
