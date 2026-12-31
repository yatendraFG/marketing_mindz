"""performance numbers of posts

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('post_metrics',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('post_id', sa.Integer(), nullable=False),
    sa.Column('metric', sa.Enum('views', 'likes', 'comments', 'shares', 'saves', 'clicks', name='metric', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('value', sa.BigInteger(), nullable=False),
    sa.Column('measured_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_post_metrics_company_id')),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_post_metrics_post_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_post_metrics')),
    sa.UniqueConstraint('post_id', 'metric', name=op.f('uq_post_metrics_post_id_metric'))
    )
    op.create_index(op.f('ix_post_metrics_company_id'), 'post_metrics', ['company_id'], unique=False)


def downgrade() -> None:
    op.drop_table('post_metrics')
