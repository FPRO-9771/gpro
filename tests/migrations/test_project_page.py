"""The migration that adds the project page's links and build list, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE, AFTER = 'c4e8b27d9a51', 'e5a1c7d48b30'
NEW = {'project_link', 'bought_item', 'store_order', 'order_line', 'build_change'}


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=BEFORE)
        with db.engine.begin() as connection:
            # An earlier migration makes the first season
            connection.execute(sa.text("INSERT INTO project (id, season_id, name) SELECT 1, MIN(id), 'Robot' FROM season"))
            connection.execute(sa.text(
                "INSERT INTO part (id, name, version, project_id, category_id, tube_axis) "
                "VALUES ('a', 'Plate', 1, 1, 1, 'y')"))
        upgrade(revision=AFTER)
        with db.engine.connect() as connection:
            assert connection.execute(sa.text('SELECT need FROM part')).scalar() == 1
            # Off for every project until someone turns it on
            assert connection.execute(sa.text('SELECT counting_since FROM project')).scalar() is None
        found = sa.inspect(db.engine)
        assert NEW <= set(found.get_table_names())
        assert 'need' in {column['name'] for column in found.get_columns('printed_part')}
        # What the migration makes is what the models say. test_prints_from_files.py has printed_part, and
        # test_undo_build_changes.py build_change
        for table in [*NEW - {'build_change'}, 'project', 'part', 'print_run']:
            assert ({column['name'] for column in found.get_columns(table)}
                    == set(db.metadata.tables[table].columns.keys())), table
            assert ({index['name'] for index in found.get_indexes(table)}
                    >= {index.name for index in db.metadata.tables[table].indexes if 'lower' not in str(index.expressions)
                        and 'season' not in index.name}), table

        downgrade(revision=BEFORE)
        found = sa.inspect(db.engine)
        assert not NEW & set(found.get_table_names())
        assert 'need' not in {column['name'] for column in found.get_columns('part')}
        with db.engine.connect() as connection:
            assert connection.execute(sa.text('SELECT name FROM part')).scalar() == 'Plate'
        db.engine.dispose()
