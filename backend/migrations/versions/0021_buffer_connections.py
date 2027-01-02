"""each company's own sign-in at Buffer

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = '0021'
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'buffer_connections',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('access_token', sa.Text(), nullable=False),
        sa.Column('refresh_token', sa.Text(), nullable=False),
        sa.Column('expires_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('has_ended', sa.Boolean(), nullable=False),
        sa.Column('signed_in_by_id', sa.Integer(), nullable=False),
        sa.Column('signed_in_at', mysql.DATETIME(fsp=6), nullable=False),
        sa.Column('company_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'],
                                name=op.f('fk_buffer_connections_company_id')),
        sa.ForeignKeyConstraint(['signed_in_by_id'], ['users.id'],
                                name=op.f('fk_buffer_connections_signed_in_by_id')),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_buffer_connections')),
        sa.UniqueConstraint('company_id', name=op.f('uq_buffer_connections_company_id')),
    )
    for name in ('company_id', 'signed_in_by_id'):
        op.create_index(op.f(f'ix_buffer_connections_{name}'), 'buffer_connections',
                        [name], unique=False)


def downgrade() -> None:
    op.drop_table('buffer_connections')
