"""Printed parts: the change id of the Onshape tab a model came from

Revision ID: b6e3a9f04d17
Revises: a4d7f1b93e62
Create Date: 2026-12-30 00:00:00.000000

Null for every print already here: whether it is out of date isn't known until it is got again.
"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b6e3a9f04d17'
down_revision = 'a4d7f1b93e62'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('printed_part', sa.Column('tab_version', sa.String(length=40), nullable=True))


def downgrade():
    with op.batch_alter_table('printed_part') as batch:
        batch.drop_column('tab_version')
