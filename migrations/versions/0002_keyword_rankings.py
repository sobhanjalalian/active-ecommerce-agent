"""keyword rankings (search-result positions)

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02 22:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('keyword_rankings',
    sa.Column('ranking_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('run_id', sa.String(length=40), nullable=False),
    sa.Column('raw_id', sa.Integer(), nullable=True),
    sa.Column('platform', sa.String(length=20), nullable=False),
    sa.Column('keyword', sa.String(length=200), nullable=False),
    sa.Column('platform_product_id', sa.String(length=80), nullable=False),
    sa.Column('product_id', sa.String(length=40), nullable=True),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('brand', sa.String(length=120), nullable=True),
    sa.Column('rank', sa.Integer(), nullable=False),
    sa.Column('is_sponsored', sa.Boolean(), nullable=False),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('source_url', sa.Text(), nullable=True),
    sa.Column('origin', sa.String(length=12), nullable=False),
    sa.ForeignKeyConstraint(['raw_id'], ['raw_records.raw_id'], name=op.f('fk_keyword_rankings_raw_id_raw_records')),
    sa.ForeignKeyConstraint(['run_id'], ['ingestion_runs.run_id'], name=op.f('fk_keyword_rankings_run_id_ingestion_runs')),
    sa.PrimaryKeyConstraint('ranking_id', name=op.f('pk_keyword_rankings')),
    sa.UniqueConstraint('platform', 'keyword', 'platform_product_id', 'observed_at', name='uq_keyword_ranking_natural')
    )
    with op.batch_alter_table('keyword_rankings', schema=None) as batch_op:
        batch_op.create_index('ix_kw_lookup', ['platform', 'keyword', 'observed_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('keyword_rankings', schema=None) as batch_op:
        batch_op.drop_index('ix_kw_lookup')

    op.drop_table('keyword_rankings')
