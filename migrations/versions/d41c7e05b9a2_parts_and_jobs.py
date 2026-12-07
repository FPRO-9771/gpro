"""Parts and jobs: replace project with season, category, part and job

Every project becomes a part holding one job. The job keeps the project's id,
and its operations are converted from the four lists a project stored
(drill_holes, circular_cuts, hexagonal_cuts, line_cuts) to one ordered list of
operations with points (see web/ops/operations.py). Parts go into the season
"2026 Rebuilt" and the category "Uncategorized".

The downgrade turns every job back into a project.

Revision ID: d41c7e05b9a2
Revises: 87a3057c6348
Create Date: 2026-12-07 10:00:00.000000

"""
import uuid

from alembic import op
import sqlalchemy as sa

from src.constants import OPERATION_TYPES_BY_JOB_TYPE
from web.ops.operations import OPERATION_LIST
from web.services.operation_service import OperationService


# revision identifiers, used by Alembic.
revision = 'd41c7e05b9a2'
down_revision = '87a3057c6348'
branch_labels = None
depends_on = None

SEASON_NAME = '2026 Rebuilt'
CATEGORY_NAME = 'Uncategorized'
JOB_NAMES = {'drill': 'Drill', 'cut': 'Cut'}
CURRENT_SEASON_FK = 'fk_general_settings_current_season_id_season'


def _project_table():
    return sa.table(
        'project',
        sa.column('id', sa.String), sa.column('name', sa.String),
        sa.column('created_at', sa.DateTime), sa.column('modified_at', sa.DateTime),
        sa.column('project_type', sa.String), sa.column('material_id', sa.String),
        sa.column('drill_tool_id', sa.Integer), sa.column('end_mill_tool_id', sa.Integer),
        sa.column('operations', sa.JSON), sa.column('tube_void_skip', sa.Boolean),
        sa.column('working_length', sa.Float), sa.column('tube_orientation', sa.String),
        sa.column('tube_axis', sa.String),
    )


def _convert_operations(project) -> list:
    """A project's operations as a job's operations list, checked against the schema."""
    job_type = 'drill' if project['project_type'] == 'drill' else 'cut'
    # A project only ever ran the operations of its own type
    operations = [
        operation for operation in OperationService.from_engine(project['operations'])
        if operation['type'] in OPERATION_TYPES_BY_JOB_TYPE[job_type]
    ]
    try:
        validated = OPERATION_LIST.validate_python(operations)
    except ValueError as e:
        raise ValueError(
            f"Project '{project['name']}' ({project['id']}) has operations that "
            f"can't be converted: {e}") from e
    return OperationService.normalize(
        [operation.model_dump() for operation in validated], job_type)


def upgrade():
    season = op.create_table(
        'season',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=50), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name')
    )
    category = op.create_table(
        'category',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_category_name_lower', 'category', [sa.text('lower(name)')], unique=True)
    part = op.create_table(
        'part',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('modified_at', sa.DateTime(), nullable=True),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('season_id', sa.Integer(), nullable=False),
        sa.Column('category_id', sa.Integer(), nullable=False),
        sa.Column('material_id', sa.String(length=50), nullable=True),
        sa.Column('working_length', sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(['category_id'], ['category.id']),
        sa.ForeignKeyConstraint(['material_id'], ['material.id']),
        sa.ForeignKeyConstraint(['season_id'], ['season.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_part_season_id', 'part', ['season_id'])
    op.create_index('ix_part_category_id', 'part', ['category_id'])
    job = op.create_table(
        'job',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('part_id', sa.String(length=36), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('modified_at', sa.DateTime(), nullable=True),
        sa.Column('job_type', sa.String(length=20), nullable=False),
        sa.Column('tool_id', sa.Integer(), nullable=True),
        sa.Column('operations', sa.JSON(), nullable=False),
        sa.Column('tube_void_skip', sa.Boolean(), nullable=False),
        sa.Column('tube_orientation', sa.String(length=10), nullable=True),
        sa.Column('tube_axis', sa.String(length=1), nullable=True),
        sa.ForeignKeyConstraint(['part_id'], ['part.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['tool_id'], ['tool.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_job_part_id', 'job', ['part_id'])
    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('current_season_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(CURRENT_SEASON_FK, 'season', ['current_season_id'], ['id'])

    # Move the data: one part and one job per project
    bind = op.get_bind()
    season_id = bind.execute(sa.insert(season).values(name=SEASON_NAME)).inserted_primary_key[0]
    category_id = bind.execute(
        sa.insert(category).values(name=CATEGORY_NAME)).inserted_primary_key[0]
    bind.execute(sa.text('UPDATE general_settings SET current_season_id = :season_id'),
                 {'season_id': season_id})

    project = _project_table()
    for row in bind.execute(sa.select(project).order_by(project.c.created_at)).mappings():
        is_drill = row['project_type'] == 'drill'
        part_id = str(uuid.uuid4())
        bind.execute(sa.insert(part).values(
            id=part_id,
            name=row['name'],
            created_at=row['created_at'],
            modified_at=row['modified_at'],
            version=1,
            season_id=season_id,
            category_id=category_id,
            material_id=row['material_id'],
            working_length=row['working_length'],
        ))
        bind.execute(sa.insert(job).values(
            id=row['id'],
            part_id=part_id,
            position=0,
            name=JOB_NAMES['drill' if is_drill else 'cut'],
            created_at=row['created_at'],
            modified_at=row['modified_at'],
            job_type='drill' if is_drill else 'cut',
            tool_id=row['drill_tool_id'] if is_drill else row['end_mill_tool_id'],
            operations=_convert_operations(row),
            tube_void_skip=bool(row['tube_void_skip']),
            tube_orientation=row['tube_orientation'],
            tube_axis=row['tube_axis'],
        ))

    op.drop_table('project')


def downgrade():
    project = op.create_table(
        'project',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('modified_at', sa.DateTime(), nullable=True),
        sa.Column('project_type', sa.String(length=20), nullable=False),
        sa.Column('material_id', sa.String(length=50), nullable=True),
        sa.Column('drill_tool_id', sa.Integer(), nullable=True),
        sa.Column('end_mill_tool_id', sa.Integer(), nullable=True),
        sa.Column('operations', sa.JSON(), nullable=False),
        sa.Column('tube_void_skip', sa.Boolean(), nullable=True),
        sa.Column('working_length', sa.Float(), nullable=True),
        sa.Column('tube_orientation', sa.String(length=10), nullable=True),
        sa.Column('tube_axis', sa.String(length=1), nullable=True),
        sa.ForeignKeyConstraint(['drill_tool_id'], ['tool.id']),
        sa.ForeignKeyConstraint(['end_mill_tool_id'], ['tool.id']),
        sa.ForeignKeyConstraint(['material_id'], ['material.id']),
        sa.PrimaryKeyConstraint('id')
    )

    # Move the data back: one project per job, named for its part
    bind = op.get_bind()
    part = sa.table(
        'part',
        sa.column('id', sa.String), sa.column('name', sa.String),
        sa.column('material_id', sa.String), sa.column('working_length', sa.Float),
    )
    job = sa.table(
        'job',
        sa.column('id', sa.String), sa.column('part_id', sa.String),
        sa.column('position', sa.Integer), sa.column('name', sa.String),
        sa.column('created_at', sa.DateTime), sa.column('modified_at', sa.DateTime),
        sa.column('job_type', sa.String), sa.column('tool_id', sa.Integer),
        sa.column('operations', sa.JSON), sa.column('tube_void_skip', sa.Boolean),
        sa.column('tube_orientation', sa.String), sa.column('tube_axis', sa.String),
    )
    parts = {row['id']: row for row in bind.execute(sa.select(part)).mappings()}
    jobs = bind.execute(sa.select(job).order_by(job.c.part_id, job.c.position)).mappings().all()
    jobs_per_part = {}
    for row in jobs:
        jobs_per_part[row['part_id']] = jobs_per_part.get(row['part_id'], 0) + 1

    for row in jobs:
        parent = parts[row['part_id']]
        is_drill = row['job_type'] == 'drill'
        # A part with several jobs gives several projects, told apart by the job name
        name = parent['name']
        if jobs_per_part[row['part_id']] > 1:
            name = f"{name} {row['name']}"[:200]
        bind.execute(sa.insert(project).values(
            id=row['id'],
            name=name,
            created_at=row['created_at'],
            modified_at=row['modified_at'],
            project_type=row['job_type'],
            material_id=parent['material_id'],
            drill_tool_id=row['tool_id'] if is_drill else None,
            end_mill_tool_id=None if is_drill else row['tool_id'],
            operations=OperationService.to_engine(row['operations']),
            tube_void_skip=row['tube_void_skip'],
            working_length=parent['working_length'],
            tube_orientation=row['tube_orientation'],
            tube_axis=row['tube_axis'],
        ))

    with op.batch_alter_table('general_settings', schema=None) as batch_op:
        batch_op.drop_constraint(CURRENT_SEASON_FK, type_='foreignkey')
        batch_op.drop_column('current_season_id')
    op.drop_index('ix_job_part_id', table_name='job')
    op.drop_table('job')
    op.drop_index('ix_part_category_id', table_name='part')
    op.drop_index('ix_part_season_id', table_name='part')
    op.drop_table('part')
    op.drop_index('ix_category_name_lower', table_name='category')
    op.drop_table('category')
    op.drop_table('season')
