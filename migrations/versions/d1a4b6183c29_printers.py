"""Printers: the team's 3D printers

Revision ID: d1a4b6183c29
Revises: c9f3a5072b18
Create Date: 2026-12-27 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd1a4b6183c29'
down_revision = 'c9f3a5072b18'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'printer',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=30), nullable=False),
        sa.Column('ip_address', sa.String(length=15), nullable=True),
        sa.Column('access_code', sa.String(length=20), nullable=True),
        sa.Column('serial_number', sa.String(length=30), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )


def downgrade():
    op.drop_table('printer')
