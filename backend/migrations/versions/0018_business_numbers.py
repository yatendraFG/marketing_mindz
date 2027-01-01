"""the company's own numbers, and reports about them

Revision ID: 0018
Revises: 0017
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def choice(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=32)


def upgrade() -> None:
    op.create_table('business_metrics',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('how', choice('how', 'total', 'average'), nullable=False),
    sa.Column('better', choice('better', 'more', 'less', 'neither'), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_business_metrics_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_metrics')),
    sa.UniqueConstraint('company_id', 'name', name=op.f('uq_business_metrics_company_id_name'))
    )
    op.create_index(op.f('ix_business_metrics_company_id'), 'business_metrics', ['company_id'], unique=False)
    op.create_table('business_imports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('first_day', sa.Date(), nullable=False),
    sa.Column('last_day', sa.Date(), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_business_imports_company_id')),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('fk_business_imports_uploaded_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_imports'))
    )
    op.create_index(op.f('ix_business_imports_company_id'), 'business_imports', ['company_id'], unique=False)
    op.create_index(op.f('ix_business_imports_uploaded_by_id'), 'business_imports', ['uploaded_by_id'], unique=False)
    op.create_table('business_points',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('import_id', sa.Integer(), nullable=False),
    sa.Column('metric_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('group_name', sa.String(length=200), nullable=True),
    sa.Column('total', sa.Numeric(precision=24, scale=4), nullable=False),
    sa.Column('cells', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_business_points_company_id')),
    sa.ForeignKeyConstraint(['import_id'], ['business_imports.id'], name=op.f('fk_business_points_import_id'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['metric_id'], ['business_metrics.id'], name=op.f('fk_business_points_metric_id'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_points'))
    )
    for name in ('company_id', 'import_id', 'metric_id'):
        op.create_index(op.f(f'ix_business_points_{name}'), 'business_points', [name], unique=False)
    op.create_table('business_reports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('period', choice('period', 'week', 'month', 'quarter'), nullable=False),
    sa.Column('status', choice('status', 'waiting', 'running', 'ready', 'failed'), nullable=False),
    sa.Column('error', sa.String(length=500), nullable=True),
    sa.Column('summary', sa.Text(), nullable=True),
    sa.Column('insights', sa.JSON(), nullable=False),
    sa.Column('numbers', sa.JSON(), nullable=False),
    sa.Column('gaps', sa.JSON(), nullable=False),
    sa.Column('model', sa.String(length=100), nullable=True),
    sa.Column('is_sample', sa.Boolean(), nullable=True),
    sa.Column('requested_by_id', sa.Integer(), nullable=False),
    sa.Column('created_at', mysql.DATETIME(fsp=6), nullable=False),
    sa.Column('finished_at', mysql.DATETIME(fsp=6), nullable=True),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_business_reports_company_id')),
    sa.ForeignKeyConstraint(['requested_by_id'], ['users.id'], name=op.f('fk_business_reports_requested_by_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_reports'))
    )
    for name in ('company_id', 'requested_by_id', 'status'):
        op.create_index(op.f(f'ix_business_reports_{name}'), 'business_reports', [name], unique=False)


def downgrade() -> None:
    for table in ('business_reports', 'business_points', 'business_imports', 'business_metrics'):
        op.drop_table(table)
