"""Trace lead-in: rename the 'helical' lead-in type to 'trace', drop helix pitch

The helical lead-in (a spiral beside the cut) is replaced by the trace lead-in
(down along the line of the cut itself), which every cut type can use. Stored
'helical' values, in general settings and in the lead-in of a job's
operations, become 'trace'. The helix pitch setting is no longer used.

The shop's lead-in for lines also changes from 'ramp' to 'trace'. Ramp was
only ever the default there, and an open path cut with a ramp is wrong after
its first pass (fixed since; see tests/src/test_path_cut.py). An operation's
own ramp lead-in is left alone.

The downgrade puts 'helical' back for circles and hexagons. A line could not
be helical, so a traced line becomes a ramp.

Revision ID: b7e41f0a93c5
Revises: d41c7e05b9a2
Create Date: 2026-12-08 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7e41f0a93c5'
down_revision = 'd41c7e05b9a2'
branch_labels = None
depends_on = None

SETTINGS_COLUMNS = ('circle_lead_in_type', 'hexagon_lead_in_type', 'line_lead_in_type')


def _rename_settings(renames: dict) -> None:
    """Change stored lead-in types in general settings: {column: {old: new}}."""
    for column, names in renames.items():
        for old, new in names.items():
            op.execute(
                sa.text(f'UPDATE general_settings SET {column} = :new WHERE {column} = :old')
                .bindparams(old=old, new=new))


def _rename_operations(renames: dict) -> None:
    """Change the lead-in type of every job's operations: {operation type: {old: new}}."""
    job = sa.table('job', sa.column('id', sa.String), sa.column('operations', sa.JSON))
    connection = op.get_bind()
    for row in connection.execute(sa.select(job.c.id, job.c.operations)).mappings().all():
        operations = row['operations'] or []
        changed = False
        for operation in operations:
            lead_in = operation.get('lead_in')
            new = renames.get(operation.get('type'), {}).get(lead_in['type']) if lead_in else None
            if new:
                lead_in['type'] = new
                changed = True
        if changed:
            connection.execute(
                job.update().where(job.c.id == row['id']).values(operations=operations))


def upgrade():
    _rename_settings({column: {'helical': 'trace'} for column in SETTINGS_COLUMNS})
    _rename_settings({'line_lead_in_type': {'ramp': 'trace'}})
    _rename_operations({kind: {'helical': 'trace'} for kind in ('circle', 'hexagon', 'line')})
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.drop_column('helix_pitch')


def downgrade():
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('helix_pitch', sa.Float(), nullable=True))
    op.execute('UPDATE general_settings SET helix_pitch = 0.04')
    _rename_settings({
        'circle_lead_in_type': {'trace': 'helical'},
        'hexagon_lead_in_type': {'trace': 'helical'},
        'line_lead_in_type': {'trace': 'ramp'},
    })
    _rename_operations({
        'circle': {'trace': 'helical'},
        'hexagon': {'trace': 'helical'},
        'line': {'trace': 'ramp'},
    })
