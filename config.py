import os
from datetime import timedelta

from dotenv import load_dotenv

load_dotenv()


class Config:
    """Flask application configuration."""

    # Flask core
    SECRET_KEY = os.environ.get('SECRET_KEY', 'dev-key-change-in-production')

    # Database
    # Some hosts say postgres:// but SQLAlchemy requires postgresql://. Name the
    # driver too: SQLAlchemy 2.1+ defaults to psycopg (v3), we install psycopg2.
    _database_url = os.environ.get('DATABASE_URL', 'sqlite:///gcode.db')
    for _scheme in ('postgres://', 'postgresql://'):
        if _database_url.startswith(_scheme):
            _database_url = _database_url.replace(_scheme, 'postgresql+psycopg2://', 1)
    SQLALCHEMY_DATABASE_URI = _database_url
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Where a SQLite database is kept between restarts on a host with no lasting
    # disk (see web/db_backup.py). Unset in dev.
    DB_SAVE_PATH = os.environ.get('DB_SAVE_PATH')

    # Sign-in (web/auth.py). Everyone signs in, as a user a mentor has added
    # (the first one with `flask add-user`).
    # Google sign-in needs an OAuth client (docs/deploy.md); without these two
    # only usernames and passwords work.
    GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID')
    GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET')

    # The machine key: what the agent on the shop laptop sends in place of a
    # sign-in, to report the machine's status and record cuts
    # (web/ops/machine_key_ops.py). Unset, no key is accepted
    MACHINE_KEY = os.environ.get('MACHINE_KEY')

    # How long someone stays signed in without visiting
    PERMANENT_SESSION_LIFETIME = timedelta(days=30)

    # Session security
    SESSION_COOKIE_SECURE = os.environ.get('FLASK_ENV') == 'production'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
