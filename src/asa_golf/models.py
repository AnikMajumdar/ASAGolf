from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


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
    season_id: Mapped[int] = mapped_column(ForeignKey("season.id"))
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
    player_id: Mapped[int] = mapped_column(ForeignKey("player.id"))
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
