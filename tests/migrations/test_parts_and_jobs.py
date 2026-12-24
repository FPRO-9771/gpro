"""Tests for the migration that turns projects into parts and jobs."""
import sqlalchemy as sa
import pytest
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from tests.services.test_operation_service import LEGACY_CUT, LEGACY_DRILL
from web.extensions import db

BEFORE = '87a3057c6348'
AFTER = 'd41c7e05b9a2'


@pytest.fixture
def old_database(tmp_path):
    """An app on a database as it was before the migration, with two projects."""
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    app = create_app(Config)
    with app.app_context():
        upgrade(revision=BEFORE)
        metadata = sa.MetaData()
        metadata.reflect(db.engine)
        with db.engine.begin() as connection:
            connection.execute(sa.insert(metadata.tables['general_settings']).values(id=1))
            connection.execute(sa.insert(metadata.tables['material']).values(
                id='alu', display_name='Aluminum', base_material='aluminum', form='sheet',
                thickness=0.125, gcode_standards={}))
            connection.execute(sa.insert(metadata.tables['tool']), [
                {'id': 1, 'tool_type': 'drill', 'size': 0.125, 'size_unit': 'in'},
                {'id': 2, 'tool_type': 'end_mill_2flute', 'size': 0.125, 'size_unit': 'in'},
            ])
            connection.execute(sa.insert(metadata.tables['project']), [
                {'id': 'project-drill', 'name': 'Base Plate Holes', 'project_type': 'drill',
                 'material_id': 'alu', 'drill_tool_id': 1, 'end_mill_tool_id': None,
                 'operations': LEGACY_DRILL, 'tube_void_skip': False, 'working_length': None,
                 'tube_orientation': None, 'tube_axis': 'x'},
                {'id': 'project-cut', 'name': 'Tube Slots', 'project_type': 'cut',
                 'material_id': None, 'drill_tool_id': None, 'end_mill_tool_id': 2,
                 # Holes left behind in a cut project never ran, and are dropped
                 'operations': {**LEGACY_CUT, 'drill_holes': LEGACY_DRILL['drill_holes']},
                 'tube_void_skip': None, 'working_length': 24.0,
                 'tube_orientation': 'narrow', 'tube_axis': 'y'},
            ])
        yield app
        db.session.remove()
        db.engine.dispose()


def rows(table, order_by='id'):
    with db.engine.connect() as connection:
        return connection.execute(
            sa.text(f'SELECT * FROM {table} ORDER BY {order_by}')).mappings().all()


def tables():
    return set(sa.inspect(db.engine).get_table_names())


class TestUpgrade:

    def test_each_project_becomes_a_part_with_one_job(self, old_database):
        upgrade(revision=AFTER)

        assert 'project' not in tables()
        assert [season['name'] for season in rows('season')] == ['2026 Rebuilt']
        assert [category['name'] for category in rows('category')] == ['Uncategorized']
        assert rows('general_settings')[0]['current_season_id'] == rows('season')[0]['id']

        parts = {part['name']: part for part in rows('part')}
        jobs = {job['id']: job for job in rows('job')}
        assert set(parts) == {'Base Plate Holes', 'Tube Slots'}
        assert set(jobs) == {'project-drill', 'project-cut'}

        part, job = parts['Base Plate Holes'], jobs['project-drill']
        assert (part['material_id'], part['version'], part['working_length']) == ('alu', 1, None)
        assert job['part_id'] == part['id']
        assert (job['name'], job['job_type'], job['tool_id'], job['position']) == (
            'Drill', 'drill', 1, 0)

        part, job = parts['Tube Slots'], jobs['project-cut']
        assert (part['material_id'], part['working_length']) == (None, 24.0)
        assert (job['name'], job['job_type'], job['tool_id']) == ('Cut', 'cut', 2)
        assert (job['tube_void_skip'], job['tube_orientation'], job['tube_axis']) == (
            0, 'narrow', 'y')

    def test_operations_are_converted_to_the_new_shape(self, old_database):
        upgrade()  # To the newest: the models are used to read the jobs

        from web.models import Job
        drill, cut = Job.query.get('project-drill'), Job.query.get('project-cut')
        assert [(o['type'], len(o['points'])) for o in drill.operations] == [('drill', 5)]
        assert [o['type'] for o in cut.operations] == [
            'circle', 'circle', 'hexagon', 'line', 'line']
        assert all(o['id'].startswith('op_') for o in drill.operations + cut.operations)

    def test_the_migrated_database_matches_the_models(self, old_database):
        """Every table and column the models declare exists after every migration."""
        upgrade()

        inspector = sa.inspect(db.engine)
        for table in db.metadata.sorted_tables:
            migrated = {column['name']: column for column in inspector.get_columns(table.name)}
            assert set(migrated) == {column.name for column in table.columns}, table.name
            for column in table.columns:
                assert migrated[column.name]['nullable'] == column.nullable, (
                    f'{table.name}.{column.name}')


class TestDowngrade:

    def test_each_job_becomes_a_project_again(self, old_database):
        before = rows('project')
        upgrade(revision=AFTER)
        downgrade(revision=BEFORE)

        assert not {'season', 'category', 'part', 'job'} & tables()
        assert 'current_season_id' not in rows('general_settings')[0]
        after = rows('project')
        assert [project['id'] for project in after] == [project['id'] for project in before]
        for was, now in zip(before, after):
            for column in ('name', 'project_type', 'material_id', 'drill_tool_id',
                           'end_mill_tool_id', 'working_length', 'tube_orientation', 'tube_axis'):
                assert now[column] == was[column], column

    def test_jobs_that_share_a_part_get_projects_named_for_both(self, old_database):
        upgrade()  # To the newest: the job is moved by today's service
        from web.services.job_service import JobService
        from web.models import Job
        JobService.move('project-cut', Job.query.get('project-drill').part_id)
        db.session.remove()

        downgrade(revision=BEFORE)

        assert [project['name'] for project in rows('project', 'name')] == [
            'Base Plate Holes Cut', 'Base Plate Holes Drill']
