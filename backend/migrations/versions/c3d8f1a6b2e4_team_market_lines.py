"""team market lines

Revision ID: c3d8f1a6b2e4
Revises: b8e4f2a6c1d3
Create Date: 2026-12-03 09:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c3d8f1a6b2e4'
down_revision: str | Sequence[str] | None = 'b8e4f2a6c1d3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'team_market_lines',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('game_id', sa.Integer(), nullable=False),
        sa.Column('sportsbook', sa.String(length=60), nullable=False),
        sa.Column('market', sa.String(length=20), nullable=False),
        sa.Column('side', sa.String(length=10), nullable=False),
        sa.Column('line', sa.Float(), nullable=True),
        sa.Column('price', sa.Float(), nullable=False),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['game_id'], ['games.id'], ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_team_market_lines_captured_at',
        'team_market_lines',
        ['captured_at'],
        unique=False,
    )
    op.create_index(
        'ix_team_market_lines_game_id',
        'team_market_lines',
        ['game_id'],
        unique=False,
    )
    op.create_index(
        'ix_team_market_lines_market',
        'team_market_lines',
        ['market'],
        unique=False,
    )
    op.create_index(
        'ix_team_market_lines_side',
        'team_market_lines',
        ['side'],
        unique=False,
    )
    op.create_index(
        'ix_team_market_lines_sportsbook',
        'team_market_lines',
        ['sportsbook'],
        unique=False,
    )
    op.create_index(
        'ix_team_market_lines_lookup',
        'team_market_lines',
        ['game_id', 'sportsbook', 'market', 'side', 'captured_at'],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_team_market_lines_lookup', table_name='team_market_lines')
    op.drop_index('ix_team_market_lines_sportsbook', table_name='team_market_lines')
    op.drop_index('ix_team_market_lines_side', table_name='team_market_lines')
    op.drop_index('ix_team_market_lines_market', table_name='team_market_lines')
    op.drop_index('ix_team_market_lines_game_id', table_name='team_market_lines')
    op.drop_index('ix_team_market_lines_captured_at', table_name='team_market_lines')
    op.drop_table('team_market_lines')
