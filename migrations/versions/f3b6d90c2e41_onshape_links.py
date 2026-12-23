"""Onshape links: which Onshape part a GPRO part is

Revision ID: f3b6d90c2e41
Revises: c4a8e2f17d30
Create Date: 2026-12-23 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f3b6d90c2e41'
down_revision = 'c4a8e2f17d30'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'onshape_link',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('part_id', sa.String(length=36), nullable=False),
        sa.Column('made_in', sa.String(length=10), nullable=False),
        sa.Column('document_id', sa.String(length=24), nullable=False),
        sa.Column('workspace_id', sa.String(length=24), nullable=False),
        sa.Column('element_id', sa.String(length=24), nullable=True),
        sa.Column('onshape_part_id', sa.String(length=50), nullable=True),
        sa.Column('microversion', sa.String(length=24), nullable=True),
        sa.Column('part_version', sa.Integer(), nullable=True),
        sa.Column('linked_by', sa.String(length=100), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['part_id'], ['part.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('part_id'),
    )


def downgrade():
    op.drop_table('onshape_link')
