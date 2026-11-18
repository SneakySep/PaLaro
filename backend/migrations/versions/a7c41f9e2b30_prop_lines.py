"""prop lines

Revision ID: a7c41f9e2b30
Revises: ef54ba87e9f7
Create Date: 2026-11-17 13:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'a7c41f9e2b30'
down_revision: str | Sequence[str] | None = 'ef54ba87e9f7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'prop_lines',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('game_id', sa.Integer(), nullable=False),
        sa.Column('nba_player_id', sa.Integer(), nullable=False),
        sa.Column('player_name', sa.String(length=80), nullable=False),
        sa.Column('stat', sa.String(length=20), nullable=False),
        sa.Column('line', sa.Float(), nullable=False),
        sa.Column('over_price', sa.Float(), nullable=True),
        sa.Column('under_price', sa.Float(), nullable=True),
        sa.Column('sportsbook', sa.String(length=60), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['game_id'], ['games.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_prop_lines_captured_at', 'prop_lines', ['captured_at'], unique=False
    )
    op.create_index('ix_prop_lines_game_id', 'prop_lines', ['game_id'], unique=False)
    op.create_index(
        'ix_prop_lines_nba_player_id', 'prop_lines', ['nba_player_id'], unique=False
    )
    op.create_index(
        'ix_prop_lines_sportsbook', 'prop_lines', ['sportsbook'], unique=False
    )
    op.create_index('ix_prop_lines_stat', 'prop_lines', ['stat'], unique=False)
    op.create_index(
        'ix_prop_lines_lookup',
        'prop_lines',
        ['game_id', 'nba_player_id', 'stat', 'sportsbook', 'captured_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_prop_lines_lookup', table_name='prop_lines')
    op.drop_index('ix_prop_lines_stat', table_name='prop_lines')
    op.drop_index('ix_prop_lines_sportsbook', table_name='prop_lines')
    op.drop_index('ix_prop_lines_nba_player_id', table_name='prop_lines')
    op.drop_index('ix_prop_lines_game_id', table_name='prop_lines')
    op.drop_index('ix_prop_lines_captured_at', table_name='prop_lines')
    op.drop_table('prop_lines')
