import os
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

    # Authentication
    APP_PASSWORD = os.environ.get('APP_PASSWORD')  # None means no auth required
    SESSION_TIMEOUT_MINUTES = int(os.environ.get('SESSION_TIMEOUT_MINUTES', 480))  # 8 hours

    # Session security
    SESSION_COOKIE_SECURE = os.environ.get('FLASK_ENV') == 'production'
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
