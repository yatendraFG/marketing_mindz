"""websites

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

FILES = "'pdf', 'docx', 'txt', 'xlsx', 'csv', 'pptx'"


def _allow_kinds(kinds: str) -> None:
    op.drop_constraint(op.f('ck_documents_kind'), 'documents', type_='check')
    op.create_check_constraint(op.f('ck_documents_kind'), 'documents', f"kind IN ({kinds})")


def upgrade() -> None:
    _allow_kinds(f"{FILES}, 'website'")
    op.add_column('documents', sa.Column('url', sa.String(length=500), nullable=True))
    op.alter_column('documents', 'storage_key', existing_type=sa.String(length=32), nullable=True)
    op.alter_column('document_sections', 'location', existing_type=sa.String(length=200), type_=sa.String(length=500), existing_nullable=True)


def downgrade() -> None:
    # The older version cannot keep websites. They can be read again later.
    op.execute("DELETE FROM documents WHERE kind = 'website'")
    op.execute("UPDATE document_sections SET location = LEFT(location, 200)")
    op.alter_column('document_sections', 'location', existing_type=sa.String(length=500), type_=sa.String(length=200), existing_nullable=True)
    op.alter_column('documents', 'storage_key', existing_type=sa.String(length=32), nullable=False)
    op.drop_column('documents', 'url')
    _allow_kinds(FILES)
