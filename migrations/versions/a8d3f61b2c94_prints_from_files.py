"""Printed parts that came from a file, not Onshape

Revision ID: a8d3f61b2c94
Revises: e5a1c7d48b30
Create Date: 2027-01-01 00:00:00.000000

Going back removes the parts that came from files: before this, every one had to be in Onshape.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a8d3f61b2c94'
down_revision = 'e5a1c7d48b30'
branch_labels = None
depends_on = None

ONSHAPE = {'document_id': 24, 'workspace_id': 24, 'element_id': 24, 'onshape_part_id': 50}


def upgrade():
    with op.batch_alter_table('printed_part') as batch:
        batch.add_column(sa.Column('file_name', sa.String(length=200), nullable=True))
        for column, length in ONSHAPE.items():
            batch.alter_column(column, existing_type=sa.String(length=length), nullable=True)


def downgrade():
    op.execute('UPDATE print_run SET printed_part_id = NULL WHERE printed_part_id IN '
               '(SELECT id FROM printed_part WHERE document_id IS NULL)')
    op.execute('DELETE FROM build_change WHERE printed_part_id IN '
               '(SELECT id FROM printed_part WHERE document_id IS NULL)')
    op.execute('DELETE FROM printed_part WHERE document_id IS NULL')
    with op.batch_alter_table('printed_part') as batch:
        for column, length in ONSHAPE.items():
            batch.alter_column(column, existing_type=sa.String(length=length), nullable=False)
        batch.drop_column('file_name')
