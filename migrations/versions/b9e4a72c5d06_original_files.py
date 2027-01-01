"""Printed parts from files: where the original is kept

Revision ID: b9e4a72c5d06
Revises: a8d3f61b2c94
Create Date: 2027-01-01 18:00:00.000000

Null for those uploaded before: their files weren't kept.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b9e4a72c5d06'
down_revision = 'a8d3f61b2c94'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('printed_part', sa.Column('original', sa.String(length=40), nullable=True))


def downgrade():
    op.drop_column('printed_part', 'original')
