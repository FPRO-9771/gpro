#!/usr/bin/env python3
"""Copy every row of one database into another, e.g. Postgres into SQLite.

Both databases must be at the same migration, and the target's tables must be
empty. Used to move the data off Heroku (see docs/deploy.md):

    python scripts/copy_database.py SOURCE_URL TARGET_URL
"""
import sys

from sqlalchemy import MetaData, create_engine, func, select

SKIP = {'alembic_version'}


def _engine(url):
    for scheme in ('postgres://', 'postgresql://'):
        if url.startswith(scheme):
            url = url.replace(scheme, 'postgresql+psycopg2://', 1)
    return create_engine(url)


def copy_database(source_url, target_url):
    """Copy all rows, parents before children. Returns {table name: row count}."""
    source, target = _engine(source_url), _engine(target_url)
    source_meta, target_meta = MetaData(), MetaData()
    source_meta.reflect(source)
    target_meta.reflect(target)

    def version(engine, meta):
        with engine.connect() as conn:
            return conn.execute(select(meta.tables['alembic_version'])).scalar()

    versions = version(source, source_meta), version(target, target_meta)
    if versions[0] != versions[1]:
        raise SystemExit(f'Migrations differ: source {versions[0]}, target {versions[1]}')

    names = [t.name for t in target_meta.sorted_tables if t.name not in SKIP]
    missing = set(source_meta.tables) - SKIP - set(names)
    if missing:
        raise SystemExit(f'Target has no table for: {sorted(missing)}')

    counts = {}
    with source.connect() as read, target.begin() as write:
        for name in names:
            table = target_meta.tables[name]
            if write.execute(select(func.count()).select_from(table)).scalar():
                raise SystemExit(f'Target table {name} is not empty')
            rows = [dict(row) for row in read.execute(select(source_meta.tables[name])).mappings()]
            if rows:
                write.execute(table.insert(), rows)
            counts[name] = len(rows)
    return counts


if __name__ == '__main__':
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    for table_name, count in copy_database(sys.argv[1], sys.argv[2]).items():
        print(f'{table_name}: {count} rows')
