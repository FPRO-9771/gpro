"""The migration that adds the machine-control switch and cut history."""
import sqlalchemy as sa
import pytest
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE = 'c7a1d93e5f20'
AFTER = 'd9b3f6a1c2e4'


@pytest.fixture
def old_database(tmp_path):
    """An app on a database as it was before the migration, with its settings row."""
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    app = create_app(Config)
    with app.app_context():
        upgrade(revision=BEFORE)
        metadata = sa.MetaData()
        metadata.reflect(db.engine)
        with db.engine.begin() as connection:
            connection.execute(sa.insert(metadata.tables['general_settings']).values(
                id=1, safety_height=0.5, travel_height=0.2))
        yield app
        db.session.remove()
        db.engine.dispose()


def test_machine_control_is_off_after_the_migration(old_database):
    upgrade(revision=AFTER)

    # Read as the tables are at this revision: the models have gained columns since
    read = lambda query: db.session.execute(sa.text(query)).scalar_one()
    assert read('SELECT machine_control FROM general_settings') == 'off'
    assert read('SELECT COUNT(*) FROM machine_run') == 0


def test_it_can_be_undone(old_database):
    upgrade(revision=AFTER)
    downgrade(revision=BEFORE)

    inspector = sa.inspect(db.engine)
    assert 'machine_run' not in inspector.get_table_names()
    assert 'machine_control' not in {c['name'] for c in inspector.get_columns('general_settings')}
