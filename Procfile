web: python -m web.db_backup restore && flask db upgrade && python -m web.db_backup save && gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 app:app
