"""User ops: the list of people who may sign in, kept by mentors.

Signing in itself is not an op (web/auth.py): it is how a caller comes to
have a user at all.
"""
from typing import List, Optional

from pydantic import Field

from web.ops.core import NoInput, OpContext, OpDenied, OpInput, OpKind, OpOutput, op
from web.services.user_service import MIN_PASSWORD_LENGTH, UserService

_PASSWORD_HELP = f'At least {MIN_PASSWORD_LENGTH} characters.'


# --- Shapes ---

class User(OpOutput):
    """A user. Never carries the password."""
    id: int
    name: str
    email: Optional[str] = None
    username: Optional[str] = None
    is_mentor: bool = False


class UserList(OpOutput):
    users: List[User]


class UserRef(OpInput):
    user_id: int = Field(description='Id of the user.')


class CreateUserInput(OpInput):
    name: str = Field(description="The person's name, as shown on screen.")
    email: Optional[str] = Field(
        default=None,
        description='Their Google account address, on any domain, if they sign in with Google.')
    username: Optional[str] = Field(
        default=None,
        description='A username, for someone without a Google account. Needs a password.')
    password: Optional[str] = Field(
        default=None, description=f'The password that goes with the username. {_PASSWORD_HELP}')
    is_mentor: bool = Field(default=False, description='Mentors can add and remove users.')


class UpdateUserInput(UserRef):
    """Only the fields that are sent are changed."""
    name: str = Field(default=None, description="The person's name, as shown on screen.")
    is_mentor: bool = Field(default=None, description='Mentors can add and remove users.')


class SetUserPasswordInput(UserRef):
    password: str = Field(description=f'The new password. {_PASSWORD_HELP}')


class ChangePasswordInput(OpInput):
    current_password: str = Field(description='The password you sign in with now.')
    new_password: str = Field(description=f'The password to use from now on. {_PASSWORD_HELP}')


class Done(OpOutput):
    ok: bool = True


# --- Ops ---

@op(
    name='list_users',
    description='List everyone who may sign in to GPRO, by name. Mentors only.',
    kind=OpKind.READ,
    input=NoInput,
    output=UserList,
    mentor_only=True,
)
def list_users(params: NoInput, ctx: OpContext):
    return {'users': UserService.get_all()}


@op(
    name='create_user',
    description='Let someone sign in to GPRO: with their Google account (email), or with '
                'a username and password. Mentors only.',
    kind=OpKind.WRITE,
    input=CreateUserInput,
    output=User,
    mentor_only=True,
)
def create_user(params: CreateUserInput, ctx: OpContext):
    return UserService.create(**params.model_dump())


@op(
    name='update_user',
    description="Change a user's name or whether they are a mentor. Mentors only.",
    kind=OpKind.WRITE,
    input=UpdateUserInput,
    output=User,
    mentor_only=True,
)
def update_user(params: UpdateUserInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'user_id'})
    return UserService.update(params.user_id, changes, acting_user_id=ctx.user_id)


@op(
    name='set_user_password',
    description='Give a user who signs in with a username a new password, e.g. when they '
                'have forgotten theirs. Mentors only.',
    kind=OpKind.WRITE,
    input=SetUserPasswordInput,
    output=User,
    mentor_only=True,
)
def set_user_password(params: SetUserPasswordInput, ctx: OpContext):
    return UserService.set_password(params.user_id, params.password)


@op(
    name='delete_user',
    description='Remove a user, who is signed out at once and can no longer sign in. '
                'Mentors only.',
    kind=OpKind.DESTRUCTIVE,
    input=UserRef,
    output=Done,
    mentor_only=True,
)
def delete_user(params: UserRef, ctx: OpContext):
    UserService.delete(params.user_id, acting_user_id=ctx.user_id)
    return Done()


@op(
    name='change_password',
    description='Change your own password. Only for users who sign in with a username.',
    kind=OpKind.WRITE,
    input=ChangePasswordInput,
    output=Done,
)
def change_password(params: ChangePasswordInput, ctx: OpContext):
    if ctx.user_id is None:
        raise OpDenied('Sign in to change your password')
    UserService.change_password(ctx.user_id, params.current_password, params.new_password)
    return Done()
