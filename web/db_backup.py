"""Keeps a SQLite database on a host whose disk does not last (Cloud Run).

The live database is an ordinary local file, so reads and writes are fast.
`DB_SAVE_PATH` names a copy on storage that does last (a Cloud Storage bucket
mounted as a folder):

    restore   on startup, copy the saved database down before the app starts
    save      after every request that changed data, copy a snapshot back up
              before the response is sent

Only one instance may run: two would each hold their own copy and overwrite
each other's saves. Unset `DB_SAVE_PATH` (dev, tests) and none of this runs.

    python -m web.db_backup restore | save
"""
import hashlib
import logging
import os
import shutil
import sqlite3
import sys
import threading

from flask import g
from sqlalchemy import event
from sqlalchemy.engine import make_url

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_last_saved = None      # digest of the snapshot most recently written to DB_SAVE_PATH


def local_path(database_uri):
    """File path of a SQLite database URI; None for any other database."""
    url = make_url(database_uri)
    if not url.drivername.startswith('sqlite') or url.database in (None, '', ':memory:'):
        return None
    return url.database


def _digest(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def _require_storage(saved):
    """A missing folder means the storage isn't mounted. Stop rather than start
    with an empty database and later save it over the real one."""
    folder = os.path.dirname(saved)
    if not os.path.isdir(folder):
        raise RuntimeError(f'Database storage is not available: {folder} does not exist')


def restore(local, saved):
    """Copy the saved database into place. False if nothing has been saved yet."""
    global _last_saved
    _require_storage(saved)
    if not os.path.exists(saved):
        logger.warning(f'No saved database at {saved}; starting a new one')
        return False
    os.makedirs(os.path.dirname(local) or '.', exist_ok=True)
    shutil.copyfile(saved, local + '.restoring')
    os.replace(local + '.restoring', local)
    _last_saved = _digest(local)
    return True


def save(local, saved):
    """Copy a consistent snapshot of the database to storage. False if unchanged."""
    global _last_saved
    _require_storage(saved)
    snapshot = local + '.snapshot'
    with _lock:
        if os.path.exists(snapshot):
            os.remove(snapshot)
        source, target = sqlite3.connect(local), sqlite3.connect(snapshot)
        try:
            source.backup(target)       # safe while other threads are writing
        finally:
            source.close()
            target.close()

        digest = _digest(snapshot)
        if _last_saved is None and os.path.exists(saved):
            _last_saved = _digest(saved)
        if digest == _last_saved:
            return False
        shutil.copyfile(snapshot, saved)    # a bucket replaces the whole file in one step
        _last_saved = digest
        return True


def init_app(app, db):
    """Save after each request that changed the database."""
    saved = app.config.get('DB_SAVE_PATH')
    local = local_path(app.config['SQLALCHEMY_DATABASE_URI'])
    if not saved or not local:
        return

    @event.listens_for(db.session, 'after_flush')
    def mark_changed(session, flush_context):
        try:
            g.db_changed = True
        except RuntimeError:        # outside an app context (never during a request)
            pass

    @app.after_request
    def save_changes(response):
        if g.pop('db_changed', False):
            try:
                save(local, saved)
            except Exception:
                # The change is still in the live database and goes up with the next save
                logger.exception('Could not save the database to storage')
        return response


def main(action):
    from config import Config
    logging.basicConfig(level=logging.INFO)
    saved, local = Config.DB_SAVE_PATH, local_path(Config.SQLALCHEMY_DATABASE_URI)
    if not saved or not local:
        print('DB_SAVE_PATH is not set (or the database is not SQLite): nothing to do')
        return
    done = {'restore': restore, 'save': save}[action](local, saved)
    print(f'{action}: {"done" if done else "nothing to copy"} ({local} <-> {saved})')


if __name__ == '__main__':
    main(sys.argv[1])
