"""Program limits: Z travel, top speed, spindle range, rapid clearance, depth allowance

What a generated program is checked against before it is written. The machine's
values are placeholders until they are measured at the machine
(plans/machine-control/09-bring-up.md, "Numbers GPRO's settings are waiting for").

Revision ID: c7a1d93e5f20
Revises: b7e41f0a93c5
Create Date: 2026-12-14 14:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c7a1d93e5f20'
down_revision = 'b7e41f0a93c5'
branch_labels = None
depends_on = None

# As MACHINE_PLACEHOLDERS and GENERAL_DEFAULTS in web/services/settings_service.py
# were when this was written
MACHINE = {'max_z': 4.0, 'max_feed': 200.0, 'spindle_min_rpm': 0.0, 'spindle_max_rpm': 24000.0}
GENERAL = {'rapid_clearance': 0.0, 'depth_allowance': 0.1}


def upgrade():
    with op.batch_alter_table('machine_settings', schema=None) as batch_op:
        for name in MACHINE:
            batch_op.add_column(sa.Column(name, sa.Float(), nullable=True))
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        for name in GENERAL:
            batch_op.add_column(sa.Column(name, sa.Float(), nullable=True))

    # Existing settings rows get the placeholders, so the checks are on
    for table, values in (('machine_settings', MACHINE), ('general_settings', GENERAL)):
        assignments = ', '.join(f'{name} = {value}' for name, value in values.items())
        op.execute(f'UPDATE {table} SET {assignments}')


def downgrade():
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        for name in GENERAL:
            batch_op.drop_column(name)
    with op.batch_alter_table('machine_settings', schema=None) as batch_op:
        for name in MACHINE:
            batch_op.drop_column(name)
