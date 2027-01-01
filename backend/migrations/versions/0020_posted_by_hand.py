"""posts that a person posted themselves

Revision ID: 0020
Revises: 0019
"""

import sqlalchemy as sa
from alembic import op

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'posts',
        sa.Column('is_by_hand', sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column('posts', 'is_by_hand', existing_type=sa.Boolean(),
                    existing_nullable=False, server_default=None)


def downgrade() -> None:
    op.drop_column('posts', 'is_by_hand')
