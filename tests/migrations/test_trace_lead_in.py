"""Tests for the migration that renames the helical lead-in to trace."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from tests.migrations.test_parts_and_jobs import AFTER as BEFORE, old_database, rows  # noqa: F401
from web.extensions import db

LEAD_IN_COLUMNS = ('circle_lead_in_type', 'hexagon_lead_in_type', 'line_lead_in_type')


def store_helical_lead_ins():
    """Shop settings and a hexagon's own lead-in, as they were stored before the migration."""
    with db.engine.begin() as connection:
        connection.execute(sa.text(
            "UPDATE general_settings SET circle_lead_in_type = 'helical', "
            "hexagon_lead_in_type = 'helical', line_lead_in_type = 'ramp', helix_pitch = 0.05"))
        job = sa.table('job', sa.column('id', sa.String), sa.column('operations', sa.JSON))
        operations = connection.execute(
            sa.select(job.c.operations).where(job.c.id == 'project-cut')).scalar_one()
        hexagon = next(operation for operation in operations if operation['type'] == 'hexagon')
        hexagon['lead_in'] = {'type': 'helical', 'approach_angle': 45}
        connection.execute(
            job.update().where(job.c.id == 'project-cut').values(operations=operations))


def lead_ins(job_id='project-cut'):
    """The lead-in of each of a job's operations, by operation type."""
    job = sa.table('job', sa.column('id', sa.String), sa.column('operations', sa.JSON))
    with db.engine.connect() as connection:
        operations = connection.execute(
            sa.select(job.c.operations).where(job.c.id == job_id)).scalar_one()
    return [(operation['type'], operation.get('lead_in')) for operation in operations]


class TestTraceLeadIn:

    def test_helical_becomes_trace_and_helix_pitch_goes(self, old_database):  # noqa: F811
        upgrade(revision=BEFORE)
        store_helical_lead_ins()
        ramps = [lead_in for lead_in in lead_ins() if lead_in[1] and lead_in[1]['type'] == 'ramp']

        upgrade()

        settings = rows('general_settings')[0]
        # The shop's ramp for lines becomes a trace too; an operation's own ramp stays
        assert [settings[column] for column in LEAD_IN_COLUMNS] == ['trace', 'trace', 'trace']
        assert 'helix_pitch' not in settings
        assert ('hexagon', {'type': 'trace', 'approach_angle': 45}) in lead_ins()
        assert [lead_in for lead_in in lead_ins() if lead_in in ramps] == ramps

    def test_downgrade_puts_helical_back(self, old_database):  # noqa: F811
        upgrade(revision=BEFORE)
        store_helical_lead_ins()
        before = lead_ins()
        upgrade()

        downgrade(revision=BEFORE)

        settings = rows('general_settings')[0]
        assert [settings[column] for column in LEAD_IN_COLUMNS] == ['helical', 'helical', 'ramp']
        assert settings['helix_pitch'] == 0.04
        assert lead_ins() == before
