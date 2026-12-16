"""The migration that adds the record of work zero, saved places and the probe."""
import sqlalchemy as sa
import pytest
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db
from web.services.settings_service import SettingsService

BEFORE = 'd9b3f6a1c2e4'
AFTER = 'e5b2c8d4f611'


@pytest.fixture
def old_database(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    app = create_app(Config)
    with app.app_context():
        upgrade(revision=BEFORE)
        metadata = sa.MetaData()
        metadata.reflect(db.engine)
        with db.engine.begin() as connection:
            connection.execute(sa.insert(metadata.tables['machine_settings']).values(
                id=1, max_z=4.0))
        yield app
        db.session.remove()
        db.engine.dispose()


def test_the_pucks_height_is_left_to_be_measured(old_database):
    upgrade(revision=AFTER)
    settings = SettingsService.get_machine_settings()
    assert settings.probe_height is None and settings.probe_max_travel == 1.0
    assert {'work_zero', 'machine_place'} <= set(sa.inspect(db.engine).get_table_names())


def test_it_can_be_undone(old_database):
    upgrade(revision=AFTER)
    downgrade(revision=BEFORE)
    inspector = sa.inspect(db.engine)
    assert not {'work_zero', 'machine_place'} & set(inspector.get_table_names())
    assert 'work_zero_id' not in {c['name'] for c in inspector.get_columns('machine_run')}
    assert 'probe_height' not in {c['name'] for c in inspector.get_columns('machine_settings')}
