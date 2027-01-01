"""for whom, why, where and how; the top five; platforms and language of a company

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None

CHOICES = {
    'platform': ('linkedin', 'instagram', 'facebook', 'x', 'youtube', 'pinterest'),
    'post_type': ('picture', 'carousel', 'video', 'text'),
    'priority': ('high', 'medium', 'low'),
}


def upgrade() -> None:
    op.add_column('business_profiles', sa.Column('platforms', sa.JSON(none_as_null=True), nullable=True))
    op.add_column('business_profiles', sa.Column('language', sa.String(length=50), nullable=True))
    for table in ('strategy_items', 'topics'):
        for name in ('audience', 'objective'):
            op.add_column(table, sa.Column(name, sa.String(length=200), nullable=True))
        for name, values in CHOICES.items():
            op.add_column(table, sa.Column(name, sa.String(length=32), nullable=True))
            listed = ', '.join(f"'{value}'" for value in values)
            op.create_check_constraint(op.f(f'ck_{table}_{name}'), table, f'{name} IN ({listed})')
    op.add_column('topics', sa.Column('planned_time', sa.Time(), nullable=True))
    op.add_column('strategy_items', sa.Column('period', sa.String(length=100), nullable=True))
    op.add_column('strategy_items', sa.Column('top_rank', sa.Integer(), nullable=True))
    op.create_check_constraint(op.f('ck_strategy_items_top_rank'), 'strategy_items', 'top_rank BETWEEN 1 AND 5')
    op.create_unique_constraint(op.f('uq_strategy_items_strategy_id_top_rank'), 'strategy_items', ['strategy_id', 'top_rank'])


def downgrade() -> None:
    op.drop_constraint(op.f('uq_strategy_items_strategy_id_top_rank'), 'strategy_items', type_='unique')
    op.drop_constraint(op.f('ck_strategy_items_top_rank'), 'strategy_items', type_='check')
    op.drop_column('strategy_items', 'top_rank')
    op.drop_column('strategy_items', 'period')
    op.drop_column('topics', 'planned_time')
    for table in ('topics', 'strategy_items'):
        for name in CHOICES:
            op.drop_constraint(op.f(f'ck_{table}_{name}'), table, type_='check')
            op.drop_column(table, name)
        for name in ('objective', 'audience'):
            op.drop_column(table, name)
    op.drop_column('business_profiles', 'language')
    op.drop_column('business_profiles', 'platforms')
