"""The migration that adds what a program is checked against."""
import sqlalchemy as sa
import pytest
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db
from web.services.settings_service import SettingsService

BEFORE = 'b7e41f0a93c5'
AFTER = 'c7a1d93e5f20'


@pytest.fixture
def old_database(tmp_path):
    """An app on a database as it was before the migration, with its settings rows."""
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    app = create_app(Config)
    with app.app_context():
        upgrade(revision=BEFORE)
        metadata = sa.MetaData()
        metadata.reflect(db.engine)
        with db.engine.begin() as connection:
            connection.execute(sa.insert(metadata.tables['machine_settings']).values(
                id=1, name='OMIO CNC', max_x=22.0, max_y=30.0, controller_type='mach3'))
            connection.execute(sa.insert(metadata.tables['general_settings']).values(
                id=1, safety_height=0.5, travel_height=0.2, cut_through_buffer=0.01))
        yield app
        db.session.remove()
        db.engine.dispose()


def test_existing_settings_get_the_placeholders(old_database):
    upgrade(revision=AFTER)

    machine = SettingsService.get_machine_settings()
    # Read as the table is at this revision: the model has gained columns since
    general = db.session.execute(sa.text('SELECT * FROM general_settings')).one()
    assert {name: getattr(machine, name) for name in SettingsService.MACHINE_PLACEHOLDERS} \
        == SettingsService.MACHINE_PLACEHOLDERS
    assert (machine.name, machine.max_x, machine.controller_type) == ('OMIO CNC', 22.0, 'mach3')
    # Rapids go to the surface as they always have, until a clearance is chosen
    assert general.rapid_clearance == 0.0
    assert general.depth_allowance == 0.1
    assert general.cut_through_buffer == 0.01


def test_it_can_be_undone(old_database):
    upgrade(revision=AFTER)
    downgrade(revision=BEFORE)

    columns = {column['name'] for column in sa.inspect(db.engine).get_columns('machine_settings')}
    assert 'max_z' not in columns and 'max_x' in columns
