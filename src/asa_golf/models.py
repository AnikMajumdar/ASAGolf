from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    JSON,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class DataLoad(Base):
    """One run of a loader. It is written through its own connection, so a failed load is recorded even though its
    data changes roll back. `changed` says whether the dataset's content fingerprint differs from the last
    recorded version (`asa_golf.loads`); identical reloads never count as changes."""

    __tablename__ = "data_load"
    __table_args__ = (
        CheckConstraint("loader IN ('clippd', 'clippd_backfill', 'historical')", name="ck_data_load_loader"),
        CheckConstraint("status IN ('running', 'succeeded', 'partial', 'failed')", name="ck_data_load_status"),
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="ck_data_load_finished"),
        CheckConstraint("status IN ('succeeded', 'partial') OR NOT changed", name="ck_data_load_changed"),
        CheckConstraint("(status IN ('succeeded', 'partial')) = (dataset_fingerprint IS NOT NULL)",
                        name="ck_data_load_fingerprint"),
        CheckConstraint("sources_loaded BETWEEN 0 AND sources_total", name="ck_data_load_sources"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    loader: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sources_total: Mapped[int] = mapped_column(Integer)
    sources_loaded: Mapped[int] = mapped_column(Integer)
    changed: Mapped[bool] = mapped_column(Boolean)
    dataset_fingerprint: Mapped[str | None] = mapped_column(String(64))  # sha256 of the content after the load
    detail: Mapped[dict | None] = mapped_column(JSON)  # per-source outcomes and drift; for operators, never served
    error: Mapped[str | None] = mapped_column(String(400))  # exception type, and the message unless it is a database error


class Season(Base):
    __tablename__ = "season"

    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(7), unique=True)  # e.g. "2024-25"
    start_year: Mapped[int] = mapped_column(Integer, unique=True)


class SourceDocument(Base):
    """A raw source file that rows were ingested from."""

    __tablename__ = "source_document"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))  # e.g. "clippd"
    url: Mapped[str] = mapped_column(String(512))
    raw_path: Mapped[str] = mapped_column(String(512))  # as given to the CLI; repo-relative when run from the repo root
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    retrieved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # NULL when unknown
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Tournament(Base):
    __tablename__ = "tournament"

    id: Mapped[int] = mapped_column(primary_key=True)
    clippd_tournament_id: Mapped[str] = mapped_column(String(32), unique=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("season.id"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    venue: Mapped[str] = mapped_column(String(255))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    is_complete: Mapped[bool | None] = mapped_column(Boolean)
    team_counting_scores: Mapped[int | None] = mapped_column(Integer)  # team scores counted per round, e.g. 4
    source_document_id: Mapped[int | None] = mapped_column(ForeignKey("source_document.id"))

    rounds: Mapped[list["TournamentRound"]] = relationship(cascade="all, delete-orphan")


class Course(Base):
    __tablename__ = "course"

    id: Mapped[int] = mapped_column(primary_key=True)
    clippd_course_id: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(255))


class TournamentRound(Base):
    __tablename__ = "tournament_round"
    __table_args__ = (CheckConstraint("status IN ('ACTIVE', 'CANCELLED')", name="ck_round_status"),)

    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournament.id"), primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("course.id"))
    total_par: Mapped[int] = mapped_column(Integer)
    total_yards: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default="ACTIVE")

    holes: Mapped[list["HolePar"]] = relationship(cascade="all, delete-orphan")


class HolePar(Base):
    __tablename__ = "hole_par_yards"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tournament_id", "round_number"],
            ["tournament_round.tournament_id", "tournament_round.round_number"],
            ondelete="CASCADE",
        ),
        CheckConstraint("hole_number BETWEEN 1 AND 18", name="ck_hole_number"),
    )

    tournament_id: Mapped[int] = mapped_column(primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    hole_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    par: Mapped[int] = mapped_column(Integer)
    yards: Mapped[int] = mapped_column(Integer)


class Player(Base):
    __tablename__ = "player"

    id: Mapped[int] = mapped_column(primary_key=True)
    full_name: Mapped[str] = mapped_column(String(255), unique=True)
    clippd_player_id: Mapped[str | None] = mapped_column(String(32), unique=True)


class RosterMembership(Base):
    __tablename__ = "roster_membership"

    player_id: Mapped[int] = mapped_column(ForeignKey("player.id"), primary_key=True)
    season_id: Mapped[int] = mapped_column(ForeignKey("season.id"), primary_key=True)
    source_url: Mapped[str] = mapped_column(String(512))


class RoundScore(Base):
    __tablename__ = "round_score"
    __table_args__ = (
        UniqueConstraint("tournament_id", "player_id", "round_number", name="uq_round_score"),
        ForeignKeyConstraint(
            ["tournament_id", "round_number"],
            ["tournament_round.tournament_id", "tournament_round.round_number"],
            ondelete="CASCADE",
        ),
        CheckConstraint("entry_type IN ('team', 'individual')", name="ck_entry_type"),
        CheckConstraint("starting_hole BETWEEN 1 AND 18", name="ck_starting_hole"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournament.id", ondelete="CASCADE"))
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id"), index=True)
    round_number: Mapped[int] = mapped_column(Integer)
    total_strokes: Mapped[int] = mapped_column(Integer)
    entry_type: Mapped[str] = mapped_column(String(16))  # "team" (lineup) or "individual"
    team_label: Mapped[str | None] = mapped_column(String(8))
    starting_hole: Mapped[int | None] = mapped_column(Integer)  # shotgun starts make this differ from 1

    holes: Mapped[list["HoleScore"]] = relationship(cascade="all, delete-orphan")


class HoleScore(Base):
    __tablename__ = "hole_score"
    __table_args__ = (
        CheckConstraint("hole_number BETWEEN 1 AND 18", name="ck_score_hole_number"),
        CheckConstraint("strokes BETWEEN 1 AND 20", name="ck_strokes_range"),
    )

    round_score_id: Mapped[int] = mapped_column(
        ForeignKey("round_score.id", ondelete="CASCADE"), primary_key=True
    )
    hole_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    strokes: Mapped[int] = mapped_column(Integer)


class SchoolTeam(Base):
    """A school's team as Clippd identifies it. The id is gender-specific (3540 is UC Davis women)."""

    __tablename__ = "school_team"

    id: Mapped[int] = mapped_column(primary_key=True)
    clippd_school_id: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(255))


class TeamResult(Base):
    """A team's result in one tournament. Competitors are stored only at this level, never as players."""

    __tablename__ = "team_result"
    __table_args__ = (
        UniqueConstraint("tournament_id", "school_team_id", "team_label", name="uq_team_result"),
        UniqueConstraint("id", "tournament_id", name="uq_team_result_tournament"),
        CheckConstraint("position >= 1", name="ck_team_position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tournament_id: Mapped[int] = mapped_column(ForeignKey("tournament.id", ondelete="CASCADE"))
    school_team_id: Mapped[int] = mapped_column(ForeignKey("school_team.id"))
    team_label: Mapped[str] = mapped_column(String(8))  # Clippd teamLabel; a school may enter "A" and "B" teams
    school_name_reported: Mapped[str] = mapped_column(String(255))  # name as shown on this leaderboard
    position: Mapped[int | None] = mapped_column(Integer)
    is_tied: Mapped[bool] = mapped_column(Boolean)
    rounds_counted: Mapped[int] = mapped_column(Integer)
    total_strokes: Mapped[int | None] = mapped_column(Integer)
    total_to_par: Mapped[int | None] = mapped_column(Integer)
    source_document_id: Mapped[int] = mapped_column(ForeignKey("source_document.id"))


class TeamRoundResult(Base):
    __tablename__ = "team_round_result"
    __table_args__ = (
        ForeignKeyConstraint(
            ["team_result_id", "tournament_id"],
            ["team_result.id", "team_result.tournament_id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tournament_id", "round_number"],
            ["tournament_round.tournament_id", "tournament_round.round_number"],
            ondelete="CASCADE",
        ),
        CheckConstraint("strokes > 0", name="ck_team_round_strokes"),
    )

    team_result_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    tournament_id: Mapped[int] = mapped_column(Integer)
    strokes: Mapped[int] = mapped_column(Integer)
    to_par: Mapped[int] = mapped_column(Integer)


# --- Historical round totals (2021-22 and 2022-23) -------------------------------------------------------------
# The official result PDFs of these seasons give round totals only. These tables are kept apart from the
# hole-level tables, so analytics that read rounds through hole_score can never receive a round total.
# See docs/historical-round-totals.md.

class HistEvent(Base):
    """One historical event, loaded from one official result PDF and its reviewed record."""

    __tablename__ = "hist_event"
    __table_args__ = (
        UniqueConstraint("season_id", "name", "start_date", name="uq_hist_event"),
        UniqueConstraint("id", "season_id", name="uq_hist_event_season"),
        CheckConstraint("end_date >= start_date", name="ck_hist_event_dates"),
        CheckConstraint("rounds BETWEEN 1 AND 6", name="ck_hist_event_rounds"),
        CheckConstraint("par_source IN ('printed', 'derived')", name="ck_hist_event_par_source"),
        CheckConstraint("(par_per_round IS NULL) = (par_source IS NULL)", name="ck_hist_event_par"),
        CheckConstraint("review_status IN ('validated', 'reviewed')", name="ck_hist_event_review"),
        CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name="ck_hist_event_review_note"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True)  # the record's name, e.g. 2022-10-21-stanford-intercollegiate
    season_id: Mapped[int] = mapped_column(ForeignKey("season.id"))
    name: Mapped[str] = mapped_column(String(255))  # as on the official schedule
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    venue_text: Mapped[str | None] = mapped_column(String(255))  # location on the official schedule
    course_text: Mapped[str | None] = mapped_column(String(255))  # course printed in the PDF
    rounds: Mapped[int] = mapped_column(Integer)  # rounds in the official results
    par_per_round: Mapped[int | None] = mapped_column(Integer)  # player par per round
    par_source: Mapped[str | None] = mapped_column(String(16))  # printed in the PDF, or derived from every row's to-par
    schedule_game_ids: Mapped[str] = mapped_column(String(255))  # official schedule ids, comma separated
    source_document_id: Mapped[int] = mapped_column(ForeignKey("source_document.id"))
    record_path: Mapped[str] = mapped_column(String(512))  # the reviewed record in the repository
    record_sha256: Mapped[str] = mapped_column(String(64))
    review_status: Mapped[str] = mapped_column(String(16))  # validated, or reviewed under documented decisions
    review_note: Mapped[str | None] = mapped_column(Text)


class HistTeamResult(Base):
    """A team's result in a historical event, as printed. Competitors are stored only at this level."""

    __tablename__ = "hist_team_result"
    __table_args__ = (
        UniqueConstraint("hist_event_id", "listing_order", name="uq_hist_team_result"),
        CheckConstraint("listing_order >= 1", name="ck_hist_team_listing_order"),
        CheckConstraint("position >= 1", name="ck_hist_team_position"),
        CheckConstraint("review_status IN ('validated', 'source_discrepancy')", name="ck_hist_team_review"),
        CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name="ck_hist_team_review_note"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    hist_event_id: Mapped[int] = mapped_column(ForeignKey("hist_event.id", ondelete="CASCADE"))
    listing_order: Mapped[int] = mapped_column(Integer)  # row in the PDF's team table; tells apart repeated names
    school_name_reported: Mapped[str] = mapped_column(String(255))
    is_uc_davis: Mapped[bool] = mapped_column(Boolean)
    school_team_id: Mapped[int | None] = mapped_column(ForeignKey("school_team.id"))  # only on an unambiguous name match
    position: Mapped[int | None] = mapped_column(Integer)
    is_tied: Mapped[bool] = mapped_column(Boolean)
    total_strokes: Mapped[int | None] = mapped_column(Integer)  # NULL when the PDF prints no total
    total_to_par: Mapped[int | None] = mapped_column(Integer)  # NULL when the PDF prints no team to-par
    review_status: Mapped[str] = mapped_column(String(24))  # source_discrepancy: kept as printed although inconsistent
    review_note: Mapped[str | None] = mapped_column(Text)


class HistTeamRound(Base):
    __tablename__ = "hist_team_round"
    __table_args__ = (
        CheckConstraint("round_number BETWEEN 1 AND 6", name="ck_hist_team_round_number"),
        CheckConstraint("strokes > 0", name="ck_hist_team_round_strokes"),
        CheckConstraint("status IN ('recorded', 'missing')", name="ck_hist_team_round_status"),
        CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name="ck_hist_team_round_recorded"),
    )

    hist_team_result_id: Mapped[int] = mapped_column(
        ForeignKey("hist_team_result.id", ondelete="CASCADE"), primary_key=True
    )
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    strokes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))


class HistPlayerResult(Base):
    """A UC Davis player's result in a historical event. Only players on that season's official roster qualify."""

    __tablename__ = "hist_player_result"
    __table_args__ = (
        UniqueConstraint("hist_event_id", "player_id", name="uq_hist_player_result"),
        ForeignKeyConstraint(
            ["hist_event_id", "season_id"], ["hist_event.id", "hist_event.season_id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["player_id", "season_id"], ["roster_membership.player_id", "roster_membership.season_id"]
        ),
        CheckConstraint("identity_basis IN ('roster_name', 'alias')", name="ck_hist_player_identity"),
        CheckConstraint("entry_type IN ('team', 'individual', 'unknown')", name="ck_hist_player_entry_type"),
        CheckConstraint("position >= 1", name="ck_hist_player_position"),
        CheckConstraint("review_status IN ('validated', 'source_discrepancy')", name="ck_hist_player_review"),
        CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name="ck_hist_player_review_note"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    hist_event_id: Mapped[int] = mapped_column(Integer)
    season_id: Mapped[int] = mapped_column(Integer)  # the event's season, so the roster key is that season's
    player_id: Mapped[int] = mapped_column(Integer, index=True)
    name_as_printed: Mapped[str] = mapped_column(String(255))  # exactly as printed, e.g. "Abigail Leighton"
    identity_basis: Mapped[str] = mapped_column(String(16))  # the roster name, or an alias from the registry
    entry_type: Mapped[str] = mapped_column(String(16))
    position_text: Mapped[str | None] = mapped_column(String(8))
    position: Mapped[int | None] = mapped_column(Integer)
    is_tied: Mapped[bool | None] = mapped_column(Boolean)
    total_strokes: Mapped[int | None] = mapped_column(Integer)
    total_to_par: Mapped[int | None] = mapped_column(Integer)
    review_status: Mapped[str] = mapped_column(String(24))
    review_note: Mapped[str | None] = mapped_column(Text)


class HistPlayerRound(Base):
    __tablename__ = "hist_player_round"
    __table_args__ = (
        CheckConstraint("round_number BETWEEN 1 AND 6", name="ck_hist_player_round_number"),
        CheckConstraint("strokes BETWEEN 55 AND 120", name="ck_hist_player_round_strokes"),
        CheckConstraint("status IN ('recorded', 'missing', 'withdrawn', 'disqualified')", name="ck_hist_player_round_status"),
        CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name="ck_hist_player_round_recorded"),
    )

    hist_player_result_id: Mapped[int] = mapped_column(
        ForeignKey("hist_player_result.id", ondelete="CASCADE"), primary_key=True
    )
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    strokes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))


class HistUnresolvedPlayerResult(Base):
    """A UC Davis result printed for someone not on that season's official roster.

    The identity is held: the row is never linked to a player, so it stays out of player analytics. Its scores
    still count in the official team result.
    """

    __tablename__ = "hist_unresolved_player_result"
    __table_args__ = (
        UniqueConstraint("hist_event_id", "name_as_printed", name="uq_hist_unresolved_player_result"),
        CheckConstraint("entry_type IN ('team', 'individual', 'unknown')", name="ck_hist_unresolved_entry_type"),
        CheckConstraint("position >= 1", name="ck_hist_unresolved_position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    hist_event_id: Mapped[int] = mapped_column(ForeignKey("hist_event.id", ondelete="CASCADE"))
    name_as_printed: Mapped[str] = mapped_column(String(255))
    entry_type: Mapped[str] = mapped_column(String(16))
    position_text: Mapped[str | None] = mapped_column(String(8))
    position: Mapped[int | None] = mapped_column(Integer)
    is_tied: Mapped[bool | None] = mapped_column(Boolean)
    total_strokes: Mapped[int | None] = mapped_column(Integer)
    total_to_par: Mapped[int | None] = mapped_column(Integer)
    hold_reason: Mapped[str] = mapped_column(Text)  # the decision that holds this identity


class HistUnresolvedPlayerRound(Base):
    __tablename__ = "hist_unresolved_player_round"
    __table_args__ = (
        CheckConstraint("round_number BETWEEN 1 AND 6", name="ck_hist_unresolved_round_number"),
        CheckConstraint("strokes BETWEEN 55 AND 120", name="ck_hist_unresolved_round_strokes"),
        CheckConstraint("status IN ('recorded', 'missing', 'withdrawn', 'disqualified')", name="ck_hist_unresolved_round_status"),
        CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name="ck_hist_unresolved_round_recorded"),
    )

    hist_unresolved_player_result_id: Mapped[int] = mapped_column(
        ForeignKey("hist_unresolved_player_result.id", ondelete="CASCADE"), primary_key=True
    )
    round_number: Mapped[int] = mapped_column(Integer, primary_key=True)
    strokes: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))
