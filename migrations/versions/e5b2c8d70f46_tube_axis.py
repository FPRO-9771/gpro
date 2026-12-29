"""Tube axis: which of the machine's axes a tube lies along

Revision ID: e5b2c8d70f46
Revises: d1a4b6183c29
Create Date: 2026-12-28 00:00:00.000000

Every tube already here is set to lie along Y too (plans/tubes.md).
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5b2c8d70f46'
down_revision = 'd1a4b6183c29'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('part', sa.Column(
        'tube_axis', sa.String(length=1), nullable=False, server_default='y'))


def downgrade():
    with op.batch_alter_table('part') as batch:
        batch.drop_column('tube_axis')
