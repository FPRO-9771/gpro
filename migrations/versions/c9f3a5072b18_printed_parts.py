"""Printed parts: parts from Onshape to be 3D printed

Revision ID: c9f3a5072b18
Revises: b8e2d4f61a07
Create Date: 2026-12-25 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c9f3a5072b18'
down_revision = 'b8e2d4f61a07'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'printed_part',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('season_id', sa.Integer(), nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=False),
        sa.Column('document_id', sa.String(length=24), nullable=False),
        sa.Column('workspace_id', sa.String(length=24), nullable=False),
        sa.Column('element_id', sa.String(length=24), nullable=False),
        sa.Column('onshape_part_id', sa.String(length=50), nullable=False),
        sa.Column('model', sa.String(length=64), nullable=False),
        sa.Column('size_mm', sa.JSON(), nullable=False),
        sa.Column('model_from', sa.DateTime(), nullable=False),
        sa.Column('added_by', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['season_id'], ['season.id']),
        sa.ForeignKeyConstraint(['category_id'], ['category.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    for column in ('season_id', 'category_id', 'document_id'):
        op.create_index(f'ix_printed_part_{column}', 'printed_part', [column])


def downgrade():
    op.drop_table('printed_part')
