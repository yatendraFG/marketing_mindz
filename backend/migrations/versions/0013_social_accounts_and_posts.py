"""social accounts and posts

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('social_accounts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('platform', sa.Enum('linkedin', 'instagram', 'facebook', 'x', 'youtube', 'pinterest', name='platform', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('is_mock', sa.Boolean(), nullable=False),
    sa.Column('status', sa.Enum('connected', 'disconnected', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('connected_by_id', sa.Integer(), nullable=False),
    sa.Column('connected_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_social_accounts_company_id')),
    sa.ForeignKeyConstraint(['connected_by_id'], ['users.id'], name=op.f('fk_social_accounts_connected_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_social_accounts')),
    sa.UniqueConstraint('company_id', 'platform', name=op.f('uq_social_accounts_company_id_platform'))
    )
    op.create_index(op.f('ix_social_accounts_company_id'), 'social_accounts', ['company_id'], unique=False)
    op.create_index(op.f('ix_social_accounts_connected_by_id'), 'social_accounts', ['connected_by_id'], unique=False)
    op.create_table('posts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.Integer(), nullable=False),
    sa.Column('content_version', sa.Integer(), nullable=False),
    sa.Column('account_id', sa.Integer(), nullable=False),
    sa.Column('is_mock', sa.Boolean(), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=True),
    sa.Column('status', sa.Enum('scheduled', 'publishing', 'published', 'failed', 'missed', 'cancelled', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('scheduled_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('tries', sa.Integer(), nullable=False),
    sa.Column('next_try_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('is_uncertain', sa.Boolean(), nullable=False),
    sa.Column('title', sa.String(length=500), nullable=True),
    sa.Column('text', sa.Text(), nullable=True),
    sa.Column('files', sa.JSON(), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('published_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.CheckConstraint("(status = 'cancelled') = (is_active IS NULL)", name=op.f('ck_posts_active')),
    sa.ForeignKeyConstraint(['account_id'], ['social_accounts.id'], name=op.f('fk_posts_account_id')),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_posts_company_id')),
    sa.ForeignKeyConstraint(['content_id'], ['contents.id'], name=op.f('fk_posts_content_id')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_posts_requested_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_posts')),
    sa.UniqueConstraint('content_id', 'is_active', name=op.f('uq_posts_content_id_is_active'))
    )
    op.create_index(op.f('ix_posts_account_id'), 'posts', ['account_id'], unique=False)
    op.create_index(op.f('ix_posts_company_id'), 'posts', ['company_id'], unique=False)
    op.create_index(op.f('ix_posts_requested_by_id'), 'posts', ['requested_by_id'], unique=False)
    op.create_index(op.f('ix_posts_scheduled_at'), 'posts', ['scheduled_at'], unique=False)
    op.create_index(op.f('ix_posts_status'), 'posts', ['status'], unique=False)


def downgrade() -> None:
    op.drop_table('posts')
    op.drop_table('social_accounts')
