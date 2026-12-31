"""content reviews

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

OLD = ('waiting', 'writing', 'draft', 'failed')
NEW = ('in_review', 'revision_requested', 'rejected', 'approved')


def _allow_statuses(names: tuple[str, ...]) -> None:
    allowed = ", ".join(f"'{name}'" for name in names)
    op.drop_constraint(op.f('ck_contents_status'), 'contents', type_='check')
    op.create_check_constraint(op.f('ck_contents_status'), 'contents', f"status IN ({allowed})")


def upgrade() -> None:
    _allow_statuses(OLD + NEW)
    op.create_table('content_reviews',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('content_id', sa.Integer(), nullable=False),
    sa.Column('content_version', sa.Integer(), nullable=False),
    sa.Column('topic_version', sa.Integer(), nullable=False),
    sa.Column('action', sa.Enum('submitted', 'approved', 'rejected', 'revision_requested', name='action', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_content_reviews_company_id')),
    sa.ForeignKeyConstraint(['content_id'], ['contents.id'], name=op.f('fk_content_reviews_content_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_content_reviews_user_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_content_reviews'))
    )
    op.create_index(op.f('ix_content_reviews_company_id'), 'content_reviews', ['company_id'], unique=False)
    op.create_index(op.f('ix_content_reviews_content_id'), 'content_reviews', ['content_id'], unique=False)
    op.create_index(op.f('ix_content_reviews_user_id'), 'content_reviews', ['user_id'], unique=False)


def downgrade() -> None:
    # The old version does not know these statuses. Nothing stays approved.
    op.execute("UPDATE contents SET status = 'draft' WHERE status IN ('in_review', 'revision_requested', 'rejected', 'approved')")
    op.drop_table('content_reviews')
    _allow_statuses(OLD)
