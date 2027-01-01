"""The project page: description, links, and what is left to make and to buy

Revision ID: e5a1c7d48b30
Revises: c4e8b27d9a51
Create Date: 2027-01-01 12:00:00.000000

Nothing is counted until someone turns it on for a project. Every part needs 1 until someone says.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e5a1c7d48b30'
down_revision = 'c4e8b27d9a51'
branch_labels = None
depends_on = None

COUNTED = ('part', 'printed_part')


def _id(name, target, size=None, ondelete='CASCADE', nullable=True):
    """A column holding an id of ``target``."""
    kind = sa.String(length=size) if size else sa.Integer()
    return sa.Column(name, kind, sa.ForeignKey(f'{target}.id', ondelete=ondelete), nullable=nullable)


def upgrade():
    op.add_column('project', sa.Column('description', sa.Text(), nullable=False, server_default=''))
    op.add_column('project', sa.Column('counting_since', sa.DateTime(), nullable=True))
    for table in COUNTED:
        op.add_column(table, sa.Column('need', sa.Integer(), nullable=False, server_default='1'))
    op.add_column('print_run', sa.Column('good', sa.Integer(), nullable=True))

    op.create_table(
        'project_link',
        sa.Column('id', sa.Integer(), primary_key=True),
        _id('project_id', 'project', nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('url', sa.String(length=2000), nullable=False),
        sa.Column('note', sa.String(length=200), nullable=False),
    )
    op.create_table(
        'bought_item',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=200), nullable=False),
        _id('project_id', 'project', ondelete=None, nullable=False),
        _id('category_id', 'category', ondelete=None, nullable=False),
        sa.Column('need', sa.Integer(), nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('url', sa.String(length=2000), nullable=False),
        sa.Column('store', sa.String(length=100), nullable=False),
        sa.Column('note', sa.String(length=500), nullable=False),
        sa.Column('asked_by', sa.String(length=150), nullable=True),
        sa.Column('lab_checked', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )
    op.create_table(
        'store_order',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('store', sa.String(length=100), nullable=False),
        sa.Column('by', sa.String(length=150), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('placed_at', sa.DateTime(), nullable=True),
        sa.Column('number', sa.String(length=100), nullable=False),
    )
    op.create_table(
        'order_line',
        sa.Column('id', sa.Integer(), primary_key=True),
        _id('order_id', 'store_order', nullable=False),
        _id('item_id', 'bought_item', size=36, nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=True),
    )
    op.create_table(
        'build_change',
        sa.Column('id', sa.Integer(), primary_key=True),
        _id('part_id', 'part', size=36),
        _id('printed_part_id', 'printed_part', size=36),
        _id('item_id', 'bought_item', size=36),
        sa.Column('what', sa.String(length=300), nullable=False),
        sa.Column('change', sa.Integer(), nullable=False),
        sa.Column('by', sa.String(length=150), nullable=True),
        sa.Column('at', sa.DateTime(), nullable=False),
        sa.Column('made_from', sa.String(length=64), nullable=True),
        _id('order_line_id', 'order_line', ondelete='SET NULL'),
    )
    for table, column in INDEXED:
        op.create_index(f'ix_{table}_{column}', table, [column])


INDEXED = (
    ('project_link', 'project_id'), ('bought_item', 'project_id'), ('bought_item', 'category_id'),
    ('order_line', 'order_id'), ('order_line', 'item_id'), ('build_change', 'part_id'),
    ('build_change', 'printed_part_id'), ('build_change', 'item_id'), ('build_change', 'order_line_id'))


def downgrade():
    for table in ('build_change', 'order_line', 'store_order', 'bought_item', 'project_link'):
        op.drop_table(table)
    for table, columns in (('print_run', ['good']), ('printed_part', ['need']), ('part', ['need']),
                           ('project', ['counting_since', 'description'])):
        with op.batch_alter_table(table) as batch:
            for column in columns:
                batch.drop_column(column)
