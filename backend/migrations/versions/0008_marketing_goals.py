"""marketing goals, business category, and JSON and Markdown files

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None

OLD_KINDS = "'pdf', 'docx', 'txt', 'xlsx', 'csv', 'pptx', 'website'"


def _allow_kinds(kinds: str) -> None:
    op.drop_constraint(op.f('ck_documents_kind'), 'documents', type_='check')
    op.create_check_constraint(op.f('ck_documents_kind'), 'documents', f"kind IN ({kinds})")


def upgrade() -> None:
    _allow_kinds(f"{OLD_KINDS}, 'json', 'md'")
    op.create_table('marketing_goals',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_marketing_goals_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_marketing_goals'))
    )
    op.create_index(op.f('ix_marketing_goals_company_id'), 'marketing_goals', ['company_id'], unique=False)
    op.add_column('business_profiles', sa.Column('category', sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column('business_profiles', 'category')
    op.drop_table('marketing_goals')
    # The older version cannot read these. The files themselves stay on the disk.
    op.execute("DELETE FROM documents WHERE kind IN ('json', 'md')")
    _allow_kinds(OLD_KINDS)
