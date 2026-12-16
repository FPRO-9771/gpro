"""Work zero: the record of each one set, saved places, and the probe's settings

Revision ID: e5b2c8d4f611
Revises: d9b3f6a1c2e4
Create Date: 2026-12-16 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5b2c8d4f611'
down_revision = 'd9b3f6a1c2e4'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'work_zero',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('part_id', sa.String(length=36), nullable=True),
        sa.Column('job_id', sa.String(length=36), nullable=True),
        sa.Column('agent_id', sa.String(length=64), nullable=False),
        sa.Column('set_at', sa.DateTime(), nullable=False),
        sa.Column('x', sa.Float(), nullable=True),
        sa.Column('y', sa.Float(), nullable=True),
        sa.Column('z', sa.Float(), nullable=True),
        sa.Column('xy_from', sa.String(length=200), nullable=True),
        sa.Column('z_from', sa.String(length=200), nullable=True),
        sa.Column('z_tool', sa.String(length=100), nullable=True),
        sa.ForeignKeyConstraint(['part_id'], ['part.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['job_id'], ['job.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('work_zero', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_work_zero_part_id'), ['part_id'], unique=False)

    op.create_table(
        'machine_place',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('x', sa.Float(), nullable=False),
        sa.Column('y', sa.Float(), nullable=False),
        sa.Column('saved_at', sa.DateTime(), nullable=False),
        sa.Column('saved_by', sa.String(length=100), nullable=True),
        sa.Column('agent_id', sa.String(length=64), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
    )

    with op.batch_alter_table('machine_run', schema=None) as batch_op:
        batch_op.add_column(sa.Column('work_zero_id', sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            'fk_machine_run_work_zero', 'work_zero', ['work_zero_id'], ['id'],
            ondelete='SET NULL')

    # The puck's height stays empty: a made-up one is a wrong depth on every cut
    with op.batch_alter_table('machine_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('probe_height', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('probe_max_travel', sa.Float(), nullable=True))
    op.execute('UPDATE machine_settings SET probe_max_travel = 1.0')


def downgrade():
    with op.batch_alter_table('machine_settings', schema=None) as batch_op:
        batch_op.drop_column('probe_max_travel')
        batch_op.drop_column('probe_height')
    with op.batch_alter_table('machine_run', schema=None) as batch_op:
        batch_op.drop_constraint('fk_machine_run_work_zero', type_='foreignkey')
        batch_op.drop_column('work_zero_id')
    op.drop_table('machine_place')
    with op.batch_alter_table('work_zero', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_work_zero_part_id'))
    op.drop_table('work_zero')
