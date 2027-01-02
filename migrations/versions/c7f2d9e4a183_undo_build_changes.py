"""The build list: what someone did can be undone

Revision ID: c7f2d9e4a183
Revises: b9e4a72c5d06
Create Date: 2027-01-02 12:00:00.000000

What was done to a bin before this can be undone too: how is read from its words, this once. Changes to
an order can't, as they didn't say which order: its amounts can be corrected instead.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c7f2d9e4a183'
down_revision = 'b9e4a72c5d06'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('build_change', sa.Column('ordered', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('build_change', sa.Column('print_id', sa.String(length=36), nullable=True))
    op.add_column('build_change', sa.Column('undo', sa.String(length=10), nullable=True))
    op.execute("UPDATE build_change SET undo = CASE "
               "WHEN what LIKE 'counted %' THEN 'count' "
               "WHEN what LIKE 'found %' OR what LIKE 'checked the lab%' THEN 'lab' ELSE 'bin' END "
               "WHERE change != 0 OR what LIKE 'checked the lab%'")


def downgrade():
    op.drop_column('build_change', 'undo')
    op.drop_column('build_change', 'print_id')
    op.drop_column('build_change', 'ordered')
