"""observed media placements (banners, sliders, carousels, store banners)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-02 23:00:00
"""
from alembic import op
import sqlalchemy as sa


revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('media_placements',
    sa.Column('placement_id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('run_id', sa.String(length=40), nullable=False),
    sa.Column('raw_id', sa.Integer(), nullable=True),
    sa.Column('platform', sa.String(length=20), nullable=False),
    sa.Column('placement_type', sa.String(length=20), nullable=False),
    sa.Column('page', sa.String(length=120), nullable=True),
    sa.Column('position', sa.Integer(), nullable=True),
    sa.Column('advertiser', sa.String(length=120), nullable=True),
    sa.Column('title', sa.Text(), nullable=True),
    sa.Column('target_url', sa.Text(), nullable=True),
    sa.Column('image_url', sa.Text(), nullable=True),
    sa.Column('evidence_uri', sa.Text(), nullable=True),
    sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('origin', sa.String(length=12), nullable=False),
    sa.ForeignKeyConstraint(['raw_id'], ['raw_records.raw_id'], name=op.f('fk_media_placements_raw_id_raw_records')),
    sa.ForeignKeyConstraint(['run_id'], ['ingestion_runs.run_id'], name=op.f('fk_media_placements_run_id_ingestion_runs')),
    sa.PrimaryKeyConstraint('placement_id', name=op.f('pk_media_placements'))
    )
    with op.batch_alter_table('media_placements', schema=None) as batch_op:
        batch_op.create_index('ix_placements_lookup', ['platform', 'observed_at'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('media_placements', schema=None) as batch_op:
        batch_op.drop_index('ix_placements_lookup')

    op.drop_table('media_placements')
