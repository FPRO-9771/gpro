"""People come from fpro.team: GPRO's own list of users goes

An Onshape call now says who it was for by their id on fpro.team, which is text.

Going back makes the table again, but empty: the people and their passwords are
only in a backup of the database (docs/deploy.md).

Revision ID: d7c2f9a4e815
Revises: a4d7f1b93e62
Create Date: 2026-12-30 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd7c2f9a4e815'
down_revision = 'a4d7f1b93e62'
branch_labels = None
depends_on = None

# The two users there were on the live site, and their ids on fpro.team
MOVED = {'1': 'd875c34351c94f8cae10f63d73f56a1a', '2': 'd60f460ebd7a4e8080384f55cfb4fbba'}


def upgrade():
    with op.batch_alter_table('onshape_call') as table:
        table.alter_column('user_id', existing_type=sa.Integer(), type_=sa.String(length=64),
                           existing_nullable=True, postgresql_using='user_id::varchar')
    _swap(MOVED)
    op.drop_table('users')


def downgrade():
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=True),
        sa.Column('username', sa.String(length=80), nullable=True),
        sa.Column('password_hash', sa.String(length=255), nullable=True),
        sa.Column('is_mentor', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email'),
        sa.UniqueConstraint('username'),
    )
    _swap({new: old for old, new in MOVED.items()})
    # Anyone who came since has no number to go back to
    op.execute("UPDATE onshape_call SET user_id = NULL WHERE length(user_id) > 9")
    with op.batch_alter_table('onshape_call') as table:
        table.alter_column('user_id', existing_type=sa.String(length=64), type_=sa.Integer(),
                           existing_nullable=True, postgresql_using='user_id::integer')


def _swap(ids):
    calls = sa.table('onshape_call', sa.column('user_id', sa.String))
    for old, new in ids.items():
        op.execute(calls.update().where(calls.c.user_id == old).values(user_id=new))
