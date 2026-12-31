"""topics

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('topic_plans',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('month', sa.Date(), nullable=False),
    sa.Column('per_week', sa.Integer(), nullable=False),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.Enum('waiting', 'running', 'ready', 'failed', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('gaps', sa.JSON(), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('is_sample', sa.Boolean(), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('finished_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('DAYOFMONTH(month) = 1', name=op.f('ck_topic_plans_month')),
    sa.CheckConstraint('per_week IN (2, 3, 5)', name=op.f('ck_topic_plans_per_week')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_topic_plans_company_id')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_topic_plans_requested_by_id')),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], name=op.f('fk_topic_plans_strategy_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_topic_plans'))
    )
    op.create_index(op.f('ix_topic_plans_company_id'), 'topic_plans', ['company_id'], unique=False)
    op.create_index(op.f('ix_topic_plans_requested_by_id'), 'topic_plans', ['requested_by_id'], unique=False)
    op.create_index(op.f('ix_topic_plans_status'), 'topic_plans', ['status'], unique=False)
    op.create_index(op.f('ix_topic_plans_strategy_id'), 'topic_plans', ['strategy_id'], unique=False)
    op.create_table('topics',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('plan_id', sa.Integer(), nullable=True),
    sa.Column('added_by_id', sa.Integer(), nullable=True),
    sa.Column('strategy_id', sa.Integer(), nullable=False),
    sa.Column('planned_on', sa.Date(), nullable=False),
    sa.Column('kind', sa.Enum('business', 'event', 'trend', 'product', 'educational', 'promotional', name='kind', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('reasoning', sa.Text(), nullable=False),
    sa.Column('evidence', sa.JSON(), nullable=False),
    sa.Column('is_sample', sa.Boolean(), nullable=False),
    sa.Column('status', sa.Enum('waiting', 'writing', 'in_review', 'revision_requested', 'rejected', 'approved', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('changed_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.CheckConstraint('(plan_id IS NULL) <> (added_by_id IS NULL)', name=op.f('ck_topics_origin')),
    sa.ForeignKeyConstraint(['added_by_id'], ['users.id'], name=op.f('fk_topics_added_by_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_topics_company_id')),
    sa.ForeignKeyConstraint(['plan_id'], ['topic_plans.id'], name=op.f('fk_topics_plan_id')),
    sa.ForeignKeyConstraint(['strategy_id'], ['strategies.id'], name=op.f('fk_topics_strategy_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_topics'))
    )
    op.create_index(op.f('ix_topics_added_by_id'), 'topics', ['added_by_id'], unique=False)
    op.create_index(op.f('ix_topics_company_id'), 'topics', ['company_id'], unique=False)
    op.create_index(op.f('ix_topics_plan_id'), 'topics', ['plan_id'], unique=False)
    op.create_index(op.f('ix_topics_planned_on'), 'topics', ['planned_on'], unique=False)
    op.create_index(op.f('ix_topics_status'), 'topics', ['status'], unique=False)
    op.create_index(op.f('ix_topics_strategy_id'), 'topics', ['strategy_id'], unique=False)
    op.create_table('topic_reviews',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('topic_version', sa.Integer(), nullable=False),
    sa.Column('action', sa.Enum('submitted', 'approved', 'rejected', 'revision_requested', name='action', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_topic_reviews_company_id')),
    sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], name=op.f('fk_topic_reviews_topic_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_topic_reviews_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_topic_reviews'))
    )
    op.create_index(op.f('ix_topic_reviews_company_id'), 'topic_reviews', ['company_id'], unique=False)
    op.create_index(op.f('ix_topic_reviews_topic_id'), 'topic_reviews', ['topic_id'], unique=False)
    op.create_index(op.f('ix_topic_reviews_user_id'), 'topic_reviews', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('topic_reviews')
    op.drop_table('topics')
    op.drop_table('topic_plans')
