"""What was sent to Onshape, and deleted parts

Revision ID: c93f7a1e5d28
Revises: b8e2d4f61a07
Create Date: 2026-12-26 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c93f7a1e5d28'
down_revision = 'b8e2d4f61a07'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('onshape_link') as table:
        table.add_column(sa.Column('sent', sa.JSON(), nullable=True))
        table.add_column(sa.Column('sent_name', sa.String(length=200), nullable=True))
        table.add_column(sa.Column('sent_at', sa.DateTime(), nullable=True))
    op.create_table(
        'deleted_part',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('deleted_at', sa.DateTime(), nullable=False),
        sa.Column('deleted_by', sa.String(length=150), nullable=True),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('deleted_part')
    with op.batch_alter_table('onshape_link') as table:
        for name in ('sent_at', 'sent_name', 'sent'):
            table.drop_column(name)
