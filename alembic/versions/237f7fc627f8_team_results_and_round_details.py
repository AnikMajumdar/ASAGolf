"""team results and round details

Adds team-level tournament results (all schools, team level only), raw-source provenance,
round status for cancelled rounds, and per-round player entry details.
Additive only: no existing table, column, or row is dropped.

Revision ID: 237f7fc627f8
Revises: 8007b6d10455
Create Date: 2026-12-18 13:08:46.663137

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '237f7fc627f8'
down_revision: Union[str, Sequence[str], None] = '8007b6d10455'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('school_team',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('clippd_school_id', sa.String(length=32), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('clippd_school_id')
    )
    op.create_table('source_document',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=32), nullable=False),
    sa.Column('url', sa.String(length=512), nullable=False),
    sa.Column('raw_path', sa.String(length=512), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('retrieved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ingested_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('sha256')
    )

    op.add_column('tournament', sa.Column('is_complete', sa.Boolean(), nullable=True))
    op.add_column('tournament', sa.Column('team_counting_scores', sa.Integer(), nullable=True))
    op.add_column('tournament', sa.Column('source_document_id', sa.Integer(), nullable=True))
    op.create_foreign_key('fk_tournament_source_document', 'tournament', 'source_document', ['source_document_id'], ['id'])

    # Every stored round was played; no cancelled round had been loaded before this revision.
    op.add_column('tournament_round', sa.Column('status', sa.String(length=16), server_default='ACTIVE', nullable=False))
    op.create_check_constraint('ck_round_status', 'tournament_round', "status IN ('ACTIVE', 'CANCELLED')")

    # Rounds loaded before this revision all came from team-lineup entries (checked against the raw pages).
    # The default fills them; it is then dropped so new rows must state their entry type.
    op.add_column('round_score', sa.Column('entry_type', sa.String(length=16), server_default='team', nullable=False))
    op.alter_column('round_score', 'entry_type', server_default=None)
    op.add_column('round_score', sa.Column('team_label', sa.String(length=8), nullable=True))
    op.add_column('round_score', sa.Column('starting_hole', sa.Integer(), nullable=True))
    op.create_check_constraint('ck_entry_type', 'round_score', "entry_type IN ('team', 'individual')")
    op.create_check_constraint('ck_starting_hole', 'round_score', 'starting_hole BETWEEN 1 AND 18')

    op.create_table('team_result',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('tournament_id', sa.Integer(), nullable=False),
    sa.Column('school_team_id', sa.Integer(), nullable=False),
    sa.Column('team_label', sa.String(length=8), nullable=False),
    sa.Column('school_name_reported', sa.String(length=255), nullable=False),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('is_tied', sa.Boolean(), nullable=False),
    sa.Column('rounds_counted', sa.Integer(), nullable=False),
    sa.Column('total_strokes', sa.Integer(), nullable=True),
    sa.Column('total_to_par', sa.Integer(), nullable=True),
    sa.Column('source_document_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('position >= 1', name='ck_team_position'),
    sa.ForeignKeyConstraint(['school_team_id'], ['school_team.id'], ),
    sa.ForeignKeyConstraint(['source_document_id'], ['source_document.id'], ),
    sa.ForeignKeyConstraint(['tournament_id'], ['tournament.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('id', 'tournament_id', name='uq_team_result_tournament'),
    sa.UniqueConstraint('tournament_id', 'school_team_id', 'team_label', name='uq_team_result')
    )
    op.create_table('team_round_result',
    sa.Column('team_result_id', sa.Integer(), nullable=False),
    sa.Column('round_number', sa.Integer(), nullable=False),
    sa.Column('tournament_id', sa.Integer(), nullable=False),
    sa.Column('strokes', sa.Integer(), nullable=False),
    sa.Column('to_par', sa.Integer(), nullable=False),
    sa.CheckConstraint('strokes > 0', name='ck_team_round_strokes'),
    sa.ForeignKeyConstraint(['team_result_id', 'tournament_id'], ['team_result.id', 'team_result.tournament_id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['tournament_id', 'round_number'], ['tournament_round.tournament_id', 'tournament_round.round_number'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('team_result_id', 'round_number')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('team_round_result')
    op.drop_table('team_result')
    op.drop_constraint('ck_starting_hole', 'round_score', type_='check')
    op.drop_constraint('ck_entry_type', 'round_score', type_='check')
    op.drop_column('round_score', 'starting_hole')
    op.drop_column('round_score', 'team_label')
    op.drop_column('round_score', 'entry_type')
    op.drop_constraint('ck_round_status', 'tournament_round', type_='check')
    op.drop_column('tournament_round', 'status')
    op.drop_constraint('fk_tournament_source_document', 'tournament', type_='foreignkey')
    op.drop_column('tournament', 'source_document_id')
    op.drop_column('tournament', 'team_counting_scores')
    op.drop_column('tournament', 'is_complete')
    op.drop_table('source_document')
    op.drop_table('school_team')
