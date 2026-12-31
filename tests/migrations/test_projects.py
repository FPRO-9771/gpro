"""The migration that puts a level of projects between seasons and parts, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from tests.migrations.test_parts_and_jobs import old_database, rows, tables  # noqa: F401
from web.extensions import db

BEFORE, AFTER = 'b6e3a9f04d17', 'c4e8b27d9a51'


def test_each_season_with_parts_gets_a_project_and_nothing_is_lost(old_database):  # noqa: F811
    upgrade(revision=BEFORE)
    with db.engine.begin() as connection:
        connection.execute(sa.text("INSERT INTO season (id, name) VALUES (7, '2027'), (8, '2028')"))
        category = connection.execute(sa.text('SELECT id FROM category')).scalar()
        connection.execute(sa.text(
            "INSERT INTO printed_part (id, name, season_id, category_id, document_id, workspace_id, "
            "element_id, onshape_part_id, model, size_mm, model_from) VALUES "
            "('print', 'R1', 7, :category, 'd', 'w', 'e', 'p', 'm', '[1, 2, 3]', '2026-12-01')"),
            {'category': category})
    old = {table: rows(table) for table in ('part', 'job', 'printed_part')}

    upgrade(revision=AFTER)

    seasons = {project['id']: project['season_id'] for project in rows('project')}
    assert {project['name'] for project in rows('project')} == {'Unsorted'}
    assert 7 in seasons.values() and 8 not in seasons.values()      # None for an empty season
    for table in ('part', 'printed_part'):
        assert [{**{key: value for key, value in row.items() if key != 'project_id'},
                 'season_id': seasons[row['project_id']]} for row in rows(table)] == [
            dict(row) for row in old[table]]
    assert rows('job') == old['job']
    [key] = [key for key in sa.inspect(db.engine).get_foreign_keys('part')
             if key['referred_table'] == 'project']
    assert key['constrained_columns'] == ['project_id']

    downgrade(revision=BEFORE)

    assert 'project' not in tables()
    for table in old:
        assert [dict(row) for row in rows(table)] == [dict(row) for row in old[table]]
