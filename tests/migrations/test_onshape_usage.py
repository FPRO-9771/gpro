"""The migration that adds Onshape usage makes the tables the models describe, and comes off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db
from web.models import OnshapeAllowance, OnshapeCall

BEFORE, AFTER = 'a7d1c3e95b20', 'b8e2d4f61a07'


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=AFTER)
        inspector = sa.inspect(db.engine)
        for model in (OnshapeCall, OnshapeAllowance):
            table = model.__table__
            assert {c['name']: c['nullable'] for c in inspector.get_columns(table.name)} == {
                c.name: c.nullable for c in table.columns}
            assert {i['name'] for i in inspector.get_indexes(table.name)} == {i.name for i in table.indexes}
        downgrade(revision=BEFORE)
        assert not {'onshape_call', 'onshape_allowance'} & set(sa.inspect(db.engine).get_table_names())
        db.engine.dispose()
