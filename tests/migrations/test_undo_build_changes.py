"""The migration that lets what someone did to a build list be undone, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE, AFTER = 'b9e4a72c5d06', 'c7f2d9e4a183'
WAS = {
    'found 1 in the lab, now in the bin': (1, 'lab'),
    'checked the lab: none': (0, 'lab'),
    'counted 2, was 5': (-3, 'count'),
    'put 2 in the bin': (2, 'bin'),
    'ordered 3 from AndyMark': (0, None),
}


def columns():
    return {c['name'] for c in sa.inspect(db.engine).get_columns('build_change')}


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=BEFORE)
        with db.engine.begin() as connection:
            for what, (change, _) in WAS.items():
                connection.execute(sa.text("INSERT INTO build_change (what, change, at) VALUES "
                                           "(:what, :change, '2027-01-01')"), {'what': what, 'change': change})
        upgrade(revision=AFTER)
        assert columns() == set(db.metadata.tables['build_change'].columns.keys())
        with db.engine.connect() as connection:
            assert dict(connection.execute(sa.text('SELECT what, undo FROM build_change')).all()) == {
                what: undo for what, (_, undo) in WAS.items()}
        downgrade(revision=BEFORE)
        assert not {'undo', 'ordered', 'print_id'} & columns()
        db.engine.dispose()
