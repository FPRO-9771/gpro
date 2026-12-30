"""The migration that notes which state of an Onshape tab a print came from, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db
from web.models import PrintedPart

BEFORE, AFTER = 'a4d7f1b93e62', 'b6e3a9f04d17'


def columns():
    return {c['name']: c['nullable'] for c in sa.inspect(db.engine).get_columns('printed_part')}


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=AFTER)
        assert columns() == {c.name: c.nullable for c in PrintedPart.__table__.columns}
        downgrade(revision=BEFORE)
        assert 'tab_version' not in columns()
        db.engine.dispose()
