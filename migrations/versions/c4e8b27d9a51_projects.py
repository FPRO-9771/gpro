"""Projects: a level between a season and its parts

Revision ID: c4e8b27d9a51
Revises: b6e3a9f04d17
Create Date: 2026-12-30 18:00:00.000000

Each season's parts go into one project, "Unsorted", to be renamed and sorted in GPRO. A part's
season is now its project's.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c4e8b27d9a51'
down_revision = 'b6e3a9f04d17'
branch_labels = None
depends_on = None

FILED = ('part', 'printed_part')


def _replace(table, old, new, target, values):
    """Swap a table's column ``old`` for ``new``, a required id in ``target``, set by ``values``."""
    op.add_column(table, sa.Column(new, sa.Integer(), nullable=True))
    op.execute(f'UPDATE {table} SET {new} = ({values})')
    op.drop_index(f'ix_{table}_{old}', table_name=table)
    with op.batch_alter_table(table) as batch:
        batch.alter_column(new, existing_type=sa.Integer(), nullable=False)
        batch.create_foreign_key(f'fk_{table}_{new}', target, [new], ['id'])
        batch.drop_column(old)
    op.create_index(f'ix_{table}_{new}', table, [new])


def upgrade():
    op.create_table(
        'project',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('season_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(['season_id'], ['season.id']),
        sa.PrimaryKeyConstraint('id'),
        sqlite_autoincrement=True,
    )
    op.create_index('ix_project_season_name', 'project',
                    ['season_id', sa.text('lower(name)')], unique=True)
    used = ' UNION '.join(f'SELECT season_id FROM {table}' for table in FILED)
    op.execute(f"INSERT INTO project (season_id, name) SELECT season_id, 'Unsorted' FROM ({used}) AS used")
    for table in FILED:
        _replace(table, 'season_id', 'project_id', 'project',
                 f'SELECT project.id FROM project WHERE project.season_id = {table}.season_id')


def downgrade():
    for table in FILED:
        _replace(table, 'project_id', 'season_id', 'season',
                 f'SELECT project.season_id FROM project WHERE project.id = {table}.project_id')
    op.drop_table('project')
