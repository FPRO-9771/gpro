"""The migration that adds Onshape links makes the table the model describes, and comes off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db
from web.models import OnshapeLink

BEFORE, AFTER = 'c4a8e2f17d30', 'f3b6d90c2e41'


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=AFTER)
        inspector = sa.inspect(db.engine)
        assert {c['name']: c['nullable'] for c in inspector.get_columns('onshape_link')} == {
            c.name: c.nullable for c in OnshapeLink.__table__.columns if not c.name.startswith('sent')}   # Added later
        assert [u['column_names'] for u in inspector.get_unique_constraints('onshape_link')] == [['part_id']]
        downgrade(revision=BEFORE)
        assert not sa.inspect(db.engine).has_table('onshape_link')
        db.engine.dispose()
