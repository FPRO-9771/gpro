"""Leaving GPRO's own list of users: Onshape calls keep whose they were, and it comes off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE, AFTER = 'a4d7f1b93e62', 'd7c2f9a4e815'
BRIAN = 'd875c34351c94f8cae10f63d73f56a1a'


def calls():
    with db.engine.connect() as connection:
        return [row[0] for row in connection.execute(sa.text('SELECT user_id FROM onshape_call ORDER BY id'))]


def add_call(user_id):
    with db.engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO onshape_call (made_at, user_id, who, run, action, method, path, status, counted) "
            "VALUES ('2026-12-28', :user_id, 'x', 'r', 'upload', 'GET', '/', 200, 1)"), {'user_id': user_id})


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=BEFORE)
        for user_id in (1, 7, None):
            add_call(user_id)
        upgrade(revision=AFTER)
        assert calls() == [BRIAN, '7', None]
        assert not sa.inspect(db.engine).has_table('users')
        assert 'ix_onshape_call_user_id' in {i['name'] for i in sa.inspect(db.engine).get_indexes('onshape_call')}
        add_call('f' * 32)
        downgrade(revision=BEFORE)
        assert calls() == [1, 7, None, None]
        assert sa.inspect(db.engine).has_table('users')
        db.engine.dispose()
