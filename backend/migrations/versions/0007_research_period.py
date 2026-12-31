"""research period, and more kinds of competitor findings

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None

CATEGORIES = (
    'trend', 'development', 'event', 'innovation', 'opportunity', 'news',
    'products', 'positioning', 'marketing', 'social_media',
)
NEW = ('services', 'launches', 'business_news', 'market_moves')


def _listed(names: tuple[str, ...]) -> str:
    return ", ".join(f"'{name}'" for name in names)


def _allow_categories(names: tuple[str, ...]) -> None:
    name, table = op.f('ck_research_findings_category'), 'research_findings'
    op.drop_constraint(name, table, type_='check')
    op.create_check_constraint(name, table, f"category IN ({_listed(names)})")


def upgrade() -> None:
    op.add_column('research_runs', sa.Column('period', sa.String(length=32), nullable=True))
    op.create_check_constraint(
        op.f('ck_research_runs_period'),
        'research_runs',
        "period IN ('week', 'month', 'quarter')",
    )
    op.execute("UPDATE research_runs SET period = 'month' WHERE kind = 'market'")
    _allow_categories(CATEGORIES + NEW)


def downgrade() -> None:
    op.execute(f"DELETE FROM research_findings WHERE category IN ({_listed(NEW)})")
    _allow_categories(CATEGORIES)
    op.drop_constraint(op.f('ck_research_runs_period'), 'research_runs', type_='check')
    op.drop_column('research_runs', 'period')
