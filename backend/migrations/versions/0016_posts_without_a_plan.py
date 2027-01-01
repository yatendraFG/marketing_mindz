"""posts without a strategy, files without a post yet, and selected ideas

Revision ID: 0016
Revises: 0015
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column('topics', 'strategy_id', existing_type=sa.Integer(), nullable=True)
    op.alter_column('media', 'topic_id', existing_type=sa.Integer(), nullable=True)
    op.create_table('saved_ideas',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('source_key', sa.String(length=600), nullable=True),
    sa.Column('added_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=True),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['added_by_id'], ['users.id'], name=op.f('fk_saved_ideas_added_by_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_saved_ideas_company_id')),
    sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], name=op.f('fk_saved_ideas_topic_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_saved_ideas'))
    )
    op.create_index(op.f('ix_saved_ideas_added_by_id'), 'saved_ideas', ['added_by_id'], unique=False)
    op.create_index(op.f('ix_saved_ideas_company_id'), 'saved_ideas', ['company_id'], unique=False)
    op.create_index(op.f('ix_saved_ideas_topic_id'), 'saved_ideas', ['topic_id'], unique=False)


def downgrade() -> None:
    op.drop_table('saved_ideas')
    # Stops with an error when there are posts without a strategy.
    op.alter_column('media', 'topic_id', existing_type=sa.Integer(), nullable=False)
    op.alter_column('topics', 'strategy_id', existing_type=sa.Integer(), nullable=False)
