"""The machine on the site: the machine-control switch, and cut history

Revision ID: d9b3f6a1c2e4
Revises: c7a1d93e5f20
Create Date: 2026-12-15 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd9b3f6a1c2e4'
down_revision = 'c7a1d93e5f20'
branch_labels = None
depends_on = None


def upgrade():
    # Off until a mentor turns it: a deploy shows students nothing new
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('machine_control', sa.String(length=10), nullable=True))
    op.execute("UPDATE general_settings SET machine_control = 'off'")

    op.create_table(
        'machine_run',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('part_id', sa.String(length=36), nullable=True),
        sa.Column('job_id', sa.String(length=36), nullable=True),
        sa.Column('part_name', sa.String(length=200), nullable=False),
        sa.Column('job_name', sa.String(length=200), nullable=False),
        sa.Column('tool', sa.String(length=100), nullable=True),
        sa.Column('agent_id', sa.String(length=64), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('outcome', sa.String(length=20), nullable=True),
        sa.ForeignKeyConstraint(['part_id'], ['part.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['job_id'], ['job.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('machine_run', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_machine_run_part_id'), ['part_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_machine_run_started_at'), ['started_at'], unique=False)


def downgrade():
    with op.batch_alter_table('machine_run', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_machine_run_started_at'))
        batch_op.drop_index(batch_op.f('ix_machine_run_part_id'))
    op.drop_table('machine_run')
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.drop_column('machine_control')
