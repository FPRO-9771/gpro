"""The migration that notes where a print's original file is kept, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE, AFTER = 'a8d3f61b2c94', 'b9e4a72c5d06'


def columns():
    return {c['name'] for c in sa.inspect(db.engine).get_columns('printed_part')}


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=AFTER)
        assert columns() == set(db.metadata.tables['printed_part'].columns.keys())
        downgrade(revision=BEFORE)
        assert 'original' not in columns()
        db.engine.dispose()
