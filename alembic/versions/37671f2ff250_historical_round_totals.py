"""historical round totals

Adds the separate hist_* tables for the 2021-22 and 2022-23 round-total results from official UC Davis PDFs
(schema approved by the project manager on 2026-12-18; see docs/historical-round-totals.md).
Additive only: seven new tables, no change to any existing table, column or row.

- Round totals never enter the hole-level tables, so hole-level analytics cannot read them.
- Competitors are stored only as team rows (hist_team_result).
- UC Davis player rows must reference that season's roster membership (hist_player_result). Rows whose
  identity is held stay in hist_unresolved_player_result, with no link to any player.

Revision ID: 37671f2ff250
Revises: 237f7fc627f8
Create Date: 2026-12-18 18:19:56.236895

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '37671f2ff250'
down_revision: Union[str, Sequence[str], None] = '237f7fc627f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('hist_event',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('slug', sa.String(length=128), nullable=False),
    sa.Column('season_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('start_date', sa.Date(), nullable=False),
    sa.Column('end_date', sa.Date(), nullable=False),
    sa.Column('venue_text', sa.String(length=255), nullable=True),
    sa.Column('course_text', sa.String(length=255), nullable=True),
    sa.Column('rounds', sa.Integer(), nullable=False),
    sa.Column('par_per_round', sa.Integer(), nullable=True),
    sa.Column('par_source', sa.String(length=16), nullable=True),
    sa.Column('schedule_game_ids', sa.String(length=255), nullable=False),
    sa.Column('source_document_id', sa.Integer(), nullable=False),
    sa.Column('record_path', sa.String(length=512), nullable=False),
    sa.Column('record_sha256', sa.String(length=64), nullable=False),
    sa.Column('review_status', sa.String(length=16), nullable=False),
    sa.Column('review_note', sa.Text(), nullable=True),
    sa.CheckConstraint("par_source IN ('printed', 'derived')", name='ck_hist_event_par_source'),
    sa.CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name='ck_hist_event_review_note'),
    sa.CheckConstraint("review_status IN ('validated', 'reviewed')", name='ck_hist_event_review'),
    sa.CheckConstraint('(par_per_round IS NULL) = (par_source IS NULL)', name='ck_hist_event_par'),
    sa.CheckConstraint('end_date >= start_date', name='ck_hist_event_dates'),
    sa.CheckConstraint('rounds BETWEEN 1 AND 6', name='ck_hist_event_rounds'),
    sa.ForeignKeyConstraint(['season_id'], ['season.id'], ),
    sa.ForeignKeyConstraint(['source_document_id'], ['source_document.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'season_id', name='uq_hist_event_season'),
    sa.UniqueConstraint('season_id', 'name', 'start_date', name='uq_hist_event'),
    sa.UniqueConstraint('slug')
    )
    op.create_table('hist_player_result',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('hist_event_id', sa.Integer(), nullable=False),
    sa.Column('season_id', sa.Integer(), nullable=False),
    sa.Column('player_id', sa.Integer(), nullable=False),
    sa.Column('name_as_printed', sa.String(length=255), nullable=False),
    sa.Column('identity_basis', sa.String(length=16), nullable=False),
    sa.Column('entry_type', sa.String(length=16), nullable=False),
    sa.Column('position_text', sa.String(length=8), nullable=True),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('is_tied', sa.Boolean(), nullable=True),
    sa.Column('total_strokes', sa.Integer(), nullable=True),
    sa.Column('total_to_par', sa.Integer(), nullable=True),
    sa.Column('review_status', sa.String(length=24), nullable=False),
    sa.Column('review_note', sa.Text(), nullable=True),
    sa.CheckConstraint("entry_type IN ('team', 'individual', 'unknown')", name='ck_hist_player_entry_type'),
    sa.CheckConstraint("identity_basis IN ('roster_name', 'alias')", name='ck_hist_player_identity'),
    sa.CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name='ck_hist_player_review_note'),
    sa.CheckConstraint("review_status IN ('validated', 'source_discrepancy')", name='ck_hist_player_review'),
    sa.CheckConstraint('position >= 1', name='ck_hist_player_position'),
    sa.ForeignKeyConstraint(['hist_event_id', 'season_id'], ['hist_event.id', 'hist_event.season_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['player_id', 'season_id'], ['roster_membership.player_id', 'roster_membership.season_id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('hist_event_id', 'player_id', name='uq_hist_player_result')
    )
    op.create_table('hist_team_result',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('hist_event_id', sa.Integer(), nullable=False),
    sa.Column('listing_order', sa.Integer(), nullable=False),
    sa.Column('school_name_reported', sa.String(length=255), nullable=False),
    sa.Column('is_uc_davis', sa.Boolean(), nullable=False),
    sa.Column('school_team_id', sa.Integer(), nullable=True),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('is_tied', sa.Boolean(), nullable=False),
    sa.Column('total_strokes', sa.Integer(), nullable=True),
    sa.Column('total_to_par', sa.Integer(), nullable=True),
    sa.Column('review_status', sa.String(length=24), nullable=False),
    sa.Column('review_note', sa.Text(), nullable=True),
    sa.CheckConstraint("review_status = 'validated' OR review_note IS NOT NULL", name='ck_hist_team_review_note'),
    sa.CheckConstraint("review_status IN ('validated', 'source_discrepancy')", name='ck_hist_team_review'),
    sa.CheckConstraint('listing_order >= 1', name='ck_hist_team_listing_order'),
    sa.CheckConstraint('position >= 1', name='ck_hist_team_position'),
    sa.ForeignKeyConstraint(['hist_event_id'], ['hist_event.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['school_team_id'], ['school_team.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('hist_event_id', 'listing_order', name='uq_hist_team_result')
    )
    op.create_table('hist_unresolved_player_result',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('hist_event_id', sa.Integer(), nullable=False),
    sa.Column('name_as_printed', sa.String(length=255), nullable=False),
    sa.Column('entry_type', sa.String(length=16), nullable=False),
    sa.Column('position_text', sa.String(length=8), nullable=True),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('is_tied', sa.Boolean(), nullable=True),
    sa.Column('total_strokes', sa.Integer(), nullable=True),
    sa.Column('total_to_par', sa.Integer(), nullable=True),
    sa.Column('hold_reason', sa.Text(), nullable=False),
    sa.CheckConstraint("entry_type IN ('team', 'individual', 'unknown')", name='ck_hist_unresolved_entry_type'),
    sa.CheckConstraint('position >= 1', name='ck_hist_unresolved_position'),
    sa.ForeignKeyConstraint(['hist_event_id'], ['hist_event.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('hist_event_id', 'name_as_printed', name='uq_hist_unresolved_player_result')
    )
    op.create_table('hist_player_round',
    sa.Column('hist_player_result_id', sa.Integer(), nullable=False),
    sa.Column('round_number', sa.Integer(), nullable=False),
    sa.Column('strokes', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name='ck_hist_player_round_recorded'),
    sa.CheckConstraint("status IN ('recorded', 'missing', 'withdrawn', 'disqualified')", name='ck_hist_player_round_status'),
    sa.CheckConstraint('round_number BETWEEN 1 AND 6', name='ck_hist_player_round_number'),
    sa.CheckConstraint('strokes BETWEEN 55 AND 120', name='ck_hist_player_round_strokes'),
    sa.ForeignKeyConstraint(['hist_player_result_id'], ['hist_player_result.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('hist_player_result_id', 'round_number')
    )
    op.create_table('hist_team_round',
    sa.Column('hist_team_result_id', sa.Integer(), nullable=False),
    sa.Column('round_number', sa.Integer(), nullable=False),
    sa.Column('strokes', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name='ck_hist_team_round_recorded'),
    sa.CheckConstraint("status IN ('recorded', 'missing')", name='ck_hist_team_round_status'),
    sa.CheckConstraint('round_number BETWEEN 1 AND 6', name='ck_hist_team_round_number'),
    sa.CheckConstraint('strokes > 0', name='ck_hist_team_round_strokes'),
    sa.ForeignKeyConstraint(['hist_team_result_id'], ['hist_team_result.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('hist_team_result_id', 'round_number')
    )
    op.create_table('hist_unresolved_player_round',
    sa.Column('hist_unresolved_player_result_id', sa.Integer(), nullable=False),
    sa.Column('round_number', sa.Integer(), nullable=False),
    sa.Column('strokes', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.CheckConstraint("(status = 'recorded') = (strokes IS NOT NULL)", name='ck_hist_unresolved_round_recorded'),
    sa.CheckConstraint("status IN ('recorded', 'missing', 'withdrawn', 'disqualified')", name='ck_hist_unresolved_round_status'),
    sa.CheckConstraint('round_number BETWEEN 1 AND 6', name='ck_hist_unresolved_round_number'),
    sa.CheckConstraint('strokes BETWEEN 55 AND 120', name='ck_hist_unresolved_round_strokes'),
    sa.ForeignKeyConstraint(['hist_unresolved_player_result_id'], ['hist_unresolved_player_result.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('hist_unresolved_player_result_id', 'round_number')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('hist_unresolved_player_round')
    op.drop_table('hist_team_round')
    op.drop_table('hist_player_round')
    op.drop_table('hist_unresolved_player_result')
    op.drop_table('hist_team_result')
    op.drop_table('hist_player_result')
    op.drop_table('hist_event')
