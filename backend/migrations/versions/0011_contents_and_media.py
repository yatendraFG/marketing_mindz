"""contents and media

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('contents',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('topic_version', sa.Integer(), nullable=False),
    sa.Column('platform', sa.Enum('linkedin', 'instagram', 'facebook', 'x', 'youtube', 'pinterest', name='platform', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('status', sa.Enum('waiting', 'writing', 'draft', 'failed', name='status', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('is_sample', sa.Boolean(), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('changed_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('caption', sa.Text(), nullable=True),
    sa.Column('title', sa.String(length=500), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('hashtags', sa.JSON(), nullable=False),
    sa.Column('call_to_action', sa.String(length=500), nullable=True),
    sa.Column('image_prompt', sa.Text(), nullable=True),
    sa.Column('video_prompt', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_contents_company_id')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_contents_requested_by_id')),
    sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], name=op.f('fk_contents_topic_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_contents')),
    sa.UniqueConstraint('topic_id', 'platform', name=op.f('uq_contents_topic_id_platform'))
    )
    op.create_index(op.f('ix_contents_company_id'), 'contents', ['company_id'], unique=False)
    op.create_index(op.f('ix_contents_requested_by_id'), 'contents', ['requested_by_id'], unique=False)
    op.create_index(op.f('ix_contents_status'), 'contents', ['status'], unique=False)
    op.create_table('media',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('topic_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('kind', sa.Enum('jpg', 'png', 'mp4', name='kind', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('storage_key', sa.String(length=32), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_media_company_id')),
    sa.ForeignKeyConstraint(['topic_id'], ['topics.id'], name=op.f('fk_media_topic_id')),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('fk_media_uploaded_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_media')),
    sa.UniqueConstraint('storage_key', name=op.f('uq_media_storage_key'))
    )
    op.create_index(op.f('ix_media_company_id'), 'media', ['company_id'], unique=False)
    op.create_index(op.f('ix_media_topic_id'), 'media', ['topic_id'], unique=False)
    op.create_index(op.f('ix_media_uploaded_by_id'), 'media', ['uploaded_by_id'], unique=False)
    op.create_table('content_media',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.Integer(), nullable=False),
    sa.Column('media_id', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_content_media_company_id')),
    sa.ForeignKeyConstraint(['content_id'], ['contents.id'], name=op.f('fk_content_media_content_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['media_id'], ['media.id'], name=op.f('fk_content_media_media_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_content_media')),
    sa.UniqueConstraint('content_id', 'media_id', name=op.f('uq_content_media_content_id_media_id'))
    )
    op.create_index(op.f('ix_content_media_company_id'), 'content_media', ['company_id'], unique=False)
    op.create_index(op.f('ix_content_media_media_id'), 'content_media', ['media_id'], unique=False)
    op.create_table('content_rewrites',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.Integer(), nullable=False),
    sa.Column('content_version', sa.Integer(), nullable=False),
    sa.Column('comment', sa.Text(), nullable=False),
    sa.Column('is_sample', sa.Boolean(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('caption', sa.Text(), nullable=True),
    sa.Column('title', sa.String(length=500), nullable=True),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('hashtags', sa.JSON(), nullable=False),
    sa.Column('call_to_action', sa.String(length=500), nullable=True),
    sa.Column('image_prompt', sa.Text(), nullable=True),
    sa.Column('video_prompt', sa.Text(), nullable=True),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_content_rewrites_company_id')),
    sa.ForeignKeyConstraint(['content_id'], ['contents.id'], name=op.f('fk_content_rewrites_content_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_content_rewrites_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_content_rewrites'))
    )
    op.create_index(op.f('ix_content_rewrites_company_id'), 'content_rewrites', ['company_id'], unique=False)
    op.create_index(op.f('ix_content_rewrites_content_id'), 'content_rewrites', ['content_id'], unique=False)
    op.create_index(op.f('ix_content_rewrites_user_id'), 'content_rewrites', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_table('content_rewrites')
    op.drop_table('content_media')
    op.drop_table('media')
    op.drop_table('contents')
