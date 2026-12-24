"""Tube sides: a tube has four sides, and a job is on one of them

Revision ID: a7d1c3e95b20
Revises: f3b6d90c2e41
Create Date: 2026-12-23 18:00:00.000000

A job on a tube said which face was up, 'wide' or 'narrow'. It now says which
of the four sides: wide becomes side 1 and narrow side 2. Skipping the hollow
and the axis the tube lies along are dropped (plans/tubes.md).
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a7d1c3e95b20'
down_revision = 'f3b6d90c2e41'
branch_labels = None
depends_on = None

_TUBE_JOBS = (
    "id IN (SELECT job.id FROM job JOIN part ON part.id = job.part_id "
    "JOIN material ON material.id = part.material_id WHERE material.form = 'tube')")


def upgrade():
    op.add_column('part', sa.Column('tube_sides', sa.JSON(), nullable=True))
    op.add_column('job', sa.Column('tube_side', sa.Integer(), nullable=True))
    op.execute(
        "UPDATE job SET tube_side = CASE WHEN tube_orientation = 'narrow' THEN 2 ELSE 1 END "
        f"WHERE {_TUBE_JOBS}")
    with op.batch_alter_table('job') as batch:
        batch.drop_column('tube_void_skip')
        batch.drop_column('tube_orientation')
        batch.drop_column('tube_axis')


def downgrade():
    with op.batch_alter_table('job') as batch:
        batch.add_column(sa.Column(
            'tube_void_skip', sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.add_column(sa.Column('tube_orientation', sa.String(length=10), nullable=True))
        batch.add_column(sa.Column('tube_axis', sa.String(length=1), nullable=True))
    # Sides 3 and 4 have no old name: they go back as the face of the same width
    op.execute(
        "UPDATE job SET tube_orientation = CASE WHEN tube_side IN (2, 4) THEN 'narrow' "
        "ELSE 'wide' END WHERE tube_side IS NOT NULL")
    with op.batch_alter_table('job') as batch:
        batch.drop_column('tube_side')
    with op.batch_alter_table('part') as batch:
        batch.drop_column('tube_sides')
