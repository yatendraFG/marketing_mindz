"""search in the pages of competitors

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('competitor_sections', sa.Column('embedding', sa.LargeBinary(), nullable=True))


def downgrade() -> None:
    op.drop_column('competitor_sections', 'embedding')
