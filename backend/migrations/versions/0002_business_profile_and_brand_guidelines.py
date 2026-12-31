"""business profile and brand guidelines

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('audiences',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('needs', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_audiences_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audiences'))
    )
    op.create_index(op.f('ix_audiences_company_id'), 'audiences', ['company_id'], unique=False)
    op.create_table('brand_guidelines',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('voice', sa.Text(), nullable=True),
    sa.Column('dos', sa.Text(), nullable=True),
    sa.Column('donts', sa.Text(), nullable=True),
    sa.Column('preferred_words', sa.JSON(), nullable=False),
    sa.Column('banned_words', sa.JSON(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_brand_guidelines_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_brand_guidelines')),
    sa.UniqueConstraint('company_id', name=op.f('uq_brand_guidelines_company_id'))
    )
    op.create_table('business_profiles',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.Column('about', sa.Text(), nullable=True),
    sa.Column('website', sa.String(length=500), nullable=True),
    sa.Column('location', sa.String(length=200), nullable=True),
    sa.Column('industry', sa.String(length=200), nullable=True),
    sa.Column('target_market', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_business_profiles_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_business_profiles')),
    sa.UniqueConstraint('company_id', name=op.f('uq_business_profiles_company_id'))
    )
    op.create_table('objectives',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('description', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_objectives_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_objectives'))
    )
    op.create_index(op.f('ix_objectives_company_id'), 'objectives', ['company_id'], unique=False)
    op.create_table('products',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Enum('product', 'service', name='kind', native_enum=False, create_constraint=True, length=32), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('company_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['company_id'], ['companies.id'], name=op.f('fk_products_company_id')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_products'))
    )
    op.create_index(op.f('ix_products_company_id'), 'products', ['company_id'], unique=False)
    op.add_column('companies', sa.Column('time_zone', sa.String(length=64), server_default='Asia/Kolkata', nullable=False))


def downgrade() -> None:
    op.drop_column('companies', 'time_zone')
    op.drop_table('products')
    op.drop_table('objectives')
    op.drop_table('business_profiles')
    op.drop_table('brand_guidelines')
    op.drop_table('audiences')
