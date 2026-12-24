"""Onshape usage: every call GPRO makes to Onshape, and the yearly allowance

Revision ID: b8e2d4f61a07
Revises: a7d1c3e95b20
Create Date: 2026-12-24 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b8e2d4f61a07'
down_revision = 'a7d1c3e95b20'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'onshape_call',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('made_at', sa.DateTime(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=True),
        sa.Column('who', sa.String(length=150), nullable=False),
        sa.Column('run', sa.String(length=32), nullable=False),
        sa.Column('action', sa.String(length=30), nullable=False),
        sa.Column('subject', sa.String(length=200), nullable=True),
        sa.Column('method', sa.String(length=10), nullable=False),
        sa.Column('path', sa.String(length=500), nullable=False),
        sa.Column('status', sa.Integer(), nullable=False),
        sa.Column('counted', sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    for column in ('made_at', 'user_id', 'run'):
        op.create_index(f'ix_onshape_call_{column}', 'onshape_call', [column])
    op.create_table(
        'onshape_allowance',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('yearly_calls', sa.Integer(), nullable=False),
        sa.Column('renews_month', sa.Integer(), nullable=False),
        sa.Column('renews_day', sa.Integer(), nullable=False),
        sa.Column('daily_per_person', sa.Integer(), nullable=False),
        sa.Column('daily_team', sa.Integer(), nullable=False),
        sa.Column('onshape_said', sa.Integer(), nullable=True),
        sa.Column('onshape_said_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('onshape_allowance')
    op.drop_table('onshape_call')
