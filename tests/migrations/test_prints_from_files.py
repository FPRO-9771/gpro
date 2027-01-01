"""The migration that lets a printed part come from a file, and off again."""
import sqlalchemy as sa
from flask_migrate import downgrade, upgrade

from app import create_app
from tests.conftest import TestConfig
from web.extensions import db

BEFORE, AFTER = 'e5a1c7d48b30', 'a8d3f61b2c94'
ONSHAPE = ('document_id', 'workspace_id', 'element_id', 'onshape_part_id')


def nullable():
    return {c['name']: c['nullable'] for c in sa.inspect(db.engine).get_columns('printed_part')}


def add(id, **fields):
    row = {'id': id, 'name': id, 'project_id': 1, 'category_id': 1, 'model': 'x', 'size_mm': '[1,1,1]',
           'model_from': '2027-01-01', **fields}
    db.session.execute(sa.text(f"INSERT INTO printed_part ({', '.join(row)}) VALUES "
                               f"({', '.join(':' + name for name in row)})"), row)


def count(id):
    """Put one in the part's bin."""
    db.session.execute(sa.text("INSERT INTO build_change (printed_part_id, what, change, at) "
                               "VALUES (:id, 'put 1 in the bin', 1, '2027-01-01')"), {'id': id})


def counted():
    return db.session.execute(sa.text('SELECT printed_part_id FROM build_change')).scalars().all()


def test_up_and_down(tmp_path):
    class Config(TestConfig):
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'migration.db'}"

    with create_app(Config).app_context():
        upgrade(revision=BEFORE)
        add('drawn', **{column: 'x' for column in ONSHAPE})
        count('drawn')
        db.session.commit()
        upgrade(revision=AFTER)
        assert counted() == ['drawn']       # the table is made again, and its counts must not go with it
        assert all(nullable()[column] for column in (*ONSHAPE, 'file_name'))
        assert set(nullable()) == set(db.metadata.tables['printed_part'].columns.keys())
        assert 'ix_printed_part_document_id' in {
            index['name'] for index in sa.inspect(db.engine).get_indexes('printed_part')}
        add('sent', file_name='sent.stl')
        count('sent')
        db.session.commit()
        downgrade(revision=BEFORE)
        assert 'file_name' not in nullable() and not any(nullable()[column] for column in ONSHAPE)
        assert counted() == ['drawn']
        assert db.session.execute(sa.text('SELECT id FROM printed_part')).scalars().all() == ['drawn']
        db.session.remove()
        db.engine.dispose()
