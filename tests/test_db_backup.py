"""SQLite kept across restarts: restore on startup, save after each change."""
import sqlite3

import pytest
from flask import g

from app import create_app
from web import db_backup
from web.extensions import db as _db
from web.models import MachineSettings, User


@pytest.fixture(autouse=True)
def fresh_state():
    db_backup._last_saved = None
    yield
    db_backup._last_saved = None


def _rows(path):
    with sqlite3.connect(path) as conn:
        return [r[0] for r in conn.execute('select name from t order by name')]


def _make(path, *names):
    with sqlite3.connect(path) as conn:
        conn.execute('create table if not exists t (name text)')
        conn.executemany('insert into t values (?)', [(n,) for n in names])


def test_local_path():
    assert db_backup.local_path('sqlite:////tmp/gpro.db') == '/tmp/gpro.db'
    assert db_backup.local_path('sqlite://') is None
    assert db_backup.local_path('postgresql+psycopg2://u:p@host/db') is None


def test_save_then_restore_round_trip(tmp_path):
    storage = tmp_path / 'bucket'
    storage.mkdir()
    local, saved = str(tmp_path / 'live.db'), str(storage / 'gpro.db')

    assert db_backup.restore(local, saved) is False         # nothing saved yet
    _make(local, 'a')
    assert db_backup.save(local, saved) is True
    assert db_backup.save(local, saved) is False            # unchanged: no second copy
    _make(local, 'b')
    assert db_backup.save(local, saved) is True

    restored = str(tmp_path / 'after-restart.db')
    assert db_backup.restore(restored, saved) is True
    assert _rows(restored) == ['a', 'b']
    assert db_backup.save(restored, saved) is False         # a restart alone saves nothing


def test_unmounted_storage_stops_startup(tmp_path):
    """Never start empty and later overwrite the real database."""
    local, saved = str(tmp_path / 'live.db'), str(tmp_path / 'not-mounted' / 'gpro.db')
    with pytest.raises(RuntimeError, match='not available'):
        db_backup.restore(local, saved)
    _make(local, 'a')
    with pytest.raises(RuntimeError, match='not available'):
        db_backup.save(local, saved)


def _signed_in_client(app):
    client = app.test_client()
    with client.session_transaction() as session:
        session['user_id'] = 1
    return client


@pytest.fixture
def saved_app(tmp_path):
    storage = tmp_path / 'bucket'
    storage.mkdir()

    class SavedConfig:
        TESTING = True
        SECRET_KEY = 'test'
        SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path / 'live.db'}"
        SQLALCHEMY_TRACK_MODIFICATIONS = False
        DB_SAVE_PATH = str(storage / 'gpro.db')

    app = create_app(SavedConfig)
    with app.app_context():
        _db.create_all()
        _db.session.add(MachineSettings(id=1, name='OMIO'))
        _db.session.add(User(id=1, name='Someone', email='someone@example.com'))
        _db.session.commit()
        g.pop('db_changed', None)    # set-up shares this app context with the requests below
        yield app, storage / 'gpro.db'
        _db.session.remove()
        _db.drop_all()


def test_request_that_writes_is_saved_before_it_returns(saved_app):
    app, saved = saved_app
    client = _signed_in_client(app)
    assert not saved.exists()                                # set-up ran outside a request

    client.get('/api/ops')
    assert not saved.exists()                                # reading saves nothing

    response = client.post('/api/ops/update_machine_settings', json={'name': 'Shop OMIO'})
    assert response.status_code == 200
    with sqlite3.connect(saved) as conn:
        assert conn.execute('select name from machine_settings').fetchall() == [('Shop OMIO',)]

    before = saved.stat().st_mtime_ns
    client.get('/api/ops')
    assert saved.stat().st_mtime_ns == before                # still nothing to save


def test_failed_save_does_not_fail_the_request(saved_app, monkeypatch):
    app, saved = saved_app
    client = _signed_in_client(app)

    def broken(local, saved):
        raise OSError('bucket unavailable')
    monkeypatch.setattr(db_backup, 'save', broken)
    response = client.post('/api/ops/update_machine_settings', json={'name': 'Shop OMIO'})
    assert response.status_code == 200
    assert MachineSettings.query.one().name == 'Shop OMIO'
