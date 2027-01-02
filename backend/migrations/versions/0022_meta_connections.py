"""each company's own sign-in at Facebook

Revision ID: 0022
Revises: 0021
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'meta_connections',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('person_token', sa.Text(), nullable=False),
        sa.Column('page_token', sa.Text(), nullable=True),
        sa.Column('page_id', sa.String(length=100), nullable=True),
        sa.Column('has_ended', sa.Boolean(), nullable=False),
        sa.Column('signed_in_by_id', sa.Integer(), nullable=False),
        sa.Column('signed_in_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'],
                                name=op.f('fk_meta_connections_company_id')),
        sa.ForeignKeyConstraint(['signed_in_by_id'], ['users.id'],
                                name=op.f('fk_meta_connections_signed_in_by_id')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_meta_connections')),
        sa.UniqueConstraint('company_id', name=op.f('uq_meta_connections_company_id')),
    )
    for name in ('company_id', 'signed_in_by_id'):
        op.create_index(op.f(f'ix_meta_connections_{name}'), 'meta_connections',
                        [name], unique=False)


def downgrade() -> None:
    op.drop_table('meta_connections')
