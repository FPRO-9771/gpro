"""Print runs: the prints sent to 3D printers, and the computers that send them

Revision ID: a4d7f1b93e62
Revises: e5b2c8d70f46
Create Date: 2026-12-29 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a4d7f1b93e62'
down_revision = 'e5b2c8d70f46'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'print_helper',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('computer', sa.String(length=60), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('set_up_by', sa.String(length=100), nullable=True),
        sa.Column('set_up_at', sa.DateTime(), nullable=False),
        sa.Column('last_seen', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('key_hash'),
    )
    op.create_table(
        'print_run',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('printed_part_id', sa.String(length=36), nullable=True),
        sa.Column('part_name', sa.String(length=200), nullable=False),
        sa.Column('printer_id', sa.Integer(), nullable=True),
        sa.Column('printer_name', sa.String(length=30), nullable=False),
        sa.Column('sent_by', sa.String(length=100), nullable=True),
        sa.Column('file', sa.String(length=64), nullable=False),
        sa.Column('spool', sa.Integer(), nullable=False),
        sa.Column('copies', sa.Integer(), nullable=False),
        sa.Column('seconds', sa.Integer(), nullable=False),
        sa.Column('grams', sa.Float(), nullable=False),
        sa.Column('state', sa.String(length=10), nullable=False),
        sa.Column('problem', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('changed_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['printed_part_id'], ['printed_part.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['printer_id'], ['printer.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    for column in ('printed_part_id', 'printer_id', 'state'):
        op.create_index(f'ix_print_run_{column}', 'print_run', [column])


def downgrade():
    op.drop_table('print_run')
    op.drop_table('print_helper')
