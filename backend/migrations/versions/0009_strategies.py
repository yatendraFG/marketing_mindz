"""strategies

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('strategies',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('months', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('waiting', 'writing', 'failed', 'draft', 'in_review', 'revision_requested', 'rejected', 'approved', 'replaced', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('title', sa.String(length=200), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('gaps', sa.JSON(), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('is_sample', sa.Boolean(), nullable=True),
    sa.Column('based_on_id', sa.Integer(), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('changed_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('months IN (1, 3, 6)', name=op.f('ck_strategies_months')),
    sa.ForeignKeyConstraint(['based_on_id'], ['strategies.id'], name=op.f('fk_strategies_based_on_id'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_strategies_company_id')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_strategies_requested_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_strategies'))
    )
    op.create_index(op.f('ix_strategies_based_on_id'), 'strategies', ['based_on_id'], unique=False)
    op.create_index(op.f('ix_strategies_company_id'), 'strategies', ['company_id'], unique=False)
    op.create_index(op.f('ix_strategies_requested_by_id'), 'strategies', ['requested_by_id'], unique=False)
    op.create_index(op.f('ix_strategies_status'), 'strategies', ['status'], unique=False)
    op.create_table('strategy_items',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('section', sa.Enum('growth', 'recommendation', 'campaign', 'audience', 'social_media', 'business', name='section', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('reasoning', sa.Text(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_strategy_items_company_id')),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], name=op.f('fk_strategy_items_strategy_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_strategy_items')),
    sa.UniqueConstraint('strategy_id', 'position', name=op.f('uq_strategy_items_strategy_id_position'))
    )
    op.create_index(op.f('ix_strategy_items_company_id'), 'strategy_items', ['company_id'], unique=False)
    op.create_table('strategy_reviews',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('strategy_version', sa.Integer(), nullable=False),
    sa.Column('action', sa.Enum('submitted', 'approved', 'rejected', 'revision_requested', name='action', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_strategy_reviews_company_id')),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], name=op.f('fk_strategy_reviews_strategy_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_strategy_reviews_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_strategy_reviews'))
    )
    op.create_index(op.f('ix_strategy_reviews_company_id'), 'strategy_reviews', ['company_id'], unique=False)
    op.create_index(op.f('ix_strategy_reviews_strategy_id'), 'strategy_reviews', ['strategy_id'], unique=False)
    op.create_index(op.f('ix_strategy_reviews_user_id'), 'strategy_reviews', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('strategy_reviews')
    op.drop_table('strategy_items')
    op.drop_table('strategies')
