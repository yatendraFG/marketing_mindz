"""which real account and post it is, outside of MarketMind

Revision ID: 0019
Revises: 0018
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('social_accounts', sa.Column('channel_id', sa.String(length=100), nullable=True))
    op.add_column('posts', sa.Column('channel_id', sa.String(length=100), nullable=True))
    op.add_column('posts', sa.Column('external_id', sa.String(length=100), nullable=True))
    op.add_column('posts', sa.Column('numbers_checked_at', mysql.DATETIME(fsp=6), nullable=True))


def downgrade() -> None:
    for name in ('numbers_checked_at', 'external_id', 'channel_id'):
        op.drop_column('posts', name)
    op.drop_column('social_accounts', 'channel_id')
