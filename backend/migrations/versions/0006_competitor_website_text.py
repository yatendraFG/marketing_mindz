"""competitor website text

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def _allow_kinds(*kinds: str) -> None:
    allowed = ", ".join(f"'{kind}'" for kind in kinds)
    op.drop_constraint(op.f('ck_research_runs_kind'), 'research_runs', type_='check')
    op.create_check_constraint(
        op.f('ck_research_runs_kind'), 'research_runs', f"kind IN ({allowed})"
    )


def upgrade() -> None:
    _allow_kinds('market', 'competitor', 'suggestions')
    op.create_table('competitor_sections',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('competitor_id', sa.Integer(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('location', sa.String(length=500), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_competitor_sections_company_id')),
    sa.ForeignKeyConstraint(['competitor_id'], ['competitors.id'], name=op.f('fk_competitor_sections_competitor_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_competitor_sections')),
    sa.UniqueConstraint('competitor_id', 'position', name=op.f('uq_competitor_sections_competitor_id_position'))
    )
    op.create_index(op.f('ix_competitor_sections_company_id'), 'competitor_sections', ['company_id'], unique=False)


def downgrade() -> None:
    op.drop_table('competitor_sections')
    op.execute("DELETE FROM research_runs WHERE kind = 'suggestions'")
    _allow_kinds('market', 'competitor')
