"""Users: who may sign in, and checking a password."""
import time
from typing import Dict, Iterable, List, Optional, Tuple

from werkzeug.security import check_password_hash, generate_password_hash

from web.extensions import db
from web.models import User
from web.services.errors import ConflictError, InvalidError, NotFoundError

MIN_PASSWORD_LENGTH = 8

# Wrong passwords in a row before a username is locked, and for how long.
# Kept in memory: the site runs as one process (docs/deploy.md).
MAX_FAILURES = 5
LOCK_SECONDS = 300
_MAX_TRACKED = 1000
_failures: Dict[str, Tuple[int, float]] = {}  # username -> (wrong so far, locked until)


def _clean(value: Optional[str]) -> Optional[str]:
    """Emails and usernames are stored trimmed and in lower case; blank is None."""
    return (value or '').strip().lower() or None


class UserService:
    """Service for the people who may sign in."""

    # --- Reading ---

    @staticmethod
    def get(user_id: Optional[int]) -> Optional[User]:
        return db.session.get(User, user_id) if user_id else None

    @staticmethod
    def require(user_id: int) -> User:
        user = UserService.get(user_id)
        if user is None:
            raise NotFoundError('User')
        return user

    @staticmethod
    def get_all() -> List[User]:
        """Every user, by name."""
        return User.query.order_by(db.func.lower(User.name)).all()

    @staticmethod
    def find_by_email(email: Optional[str]) -> Optional[User]:
        email = _clean(email)
        return User.query.filter_by(email=email).first() if email else None

    @staticmethod
    def find_by_username(username: Optional[str]) -> Optional[User]:
        username = _clean(username)
        return User.query.filter_by(username=username).first() if username else None

    # --- Changing ---

    @staticmethod
    def create(name: str, email: Optional[str] = None, username: Optional[str] = None,
               password: Optional[str] = None, is_mentor: bool = False) -> User:
        """Add a user who signs in with Google (``email``), with ``username``
        and ``password``, or either."""
        name, email, username = (name or '').strip(), _clean(email), _clean(username)
        if not name:
            raise InvalidError('A user needs a name')
        if not email and not username:
            raise InvalidError('A user needs a Google address, or a username and password')
        if username and not password:
            raise InvalidError('A username needs a password')
        if password and not username:
            raise InvalidError('A password needs a username')
        if email and UserService.find_by_email(email):
            raise ConflictError(f'{email} is already a user')
        if username and UserService.find_by_username(username):
            raise ConflictError(f'The username "{username}" is already taken')

        user = User(name=name, email=email, username=username, is_mentor=bool(is_mentor))
        if password:
            user.password_hash = UserService._hash(password)
        db.session.add(user)
        db.session.commit()
        return user

    @staticmethod
    def update(user_id: int, changes: Dict, acting_user_id: Optional[int] = None) -> User:
        """Change a user's name or whether they are a mentor."""
        user = UserService.require(user_id)
        if 'name' in changes:
            name = (changes['name'] or '').strip()
            if not name:
                raise InvalidError('A user needs a name')
            user.name = name
        if 'is_mentor' in changes:
            if user.id == acting_user_id and not changes['is_mentor']:
                raise InvalidError("You can't stop being a mentor yourself. Ask another mentor")
            user.is_mentor = bool(changes['is_mentor'])
        db.session.commit()
        return user

    @staticmethod
    def set_password(user_id: int, password: str) -> User:
        """Give a user a new password. How a forgotten one is dealt with."""
        user = UserService.require(user_id)
        if not user.username:
            raise InvalidError(f'{user.name} signs in with Google and has no password')
        user.password_hash = UserService._hash(password)
        _failures.pop(user.username, None)
        db.session.commit()
        return user

    @staticmethod
    def change_password(user_id: int, current_password: str, new_password: str) -> User:
        """A user changing their own password, which takes the current one."""
        user = UserService.require(user_id)
        if not user.has_password:
            raise InvalidError('You sign in with Google and have no password here')
        if not check_password_hash(user.password_hash, current_password or ''):
            raise InvalidError('Your current password is not right')
        return UserService.set_password(user_id, new_password)

    @staticmethod
    def delete(user_id: int, acting_user_id: Optional[int] = None) -> None:
        user = UserService.require(user_id)
        if user.id == acting_user_id:
            raise InvalidError("You can't remove yourself. Ask another mentor")
        db.session.delete(user)
        db.session.commit()

    # --- Signing in ---

    @staticmethod
    def check_password(username: str, password: str) -> Optional[User]:
        """The user with this username and password, or None.

        Raises InvalidError while the username is locked after too many wrong
        passwords in a row.
        """
        username = _clean(username)
        if not username:
            return None
        now = time.time()
        wrong, locked_until = _failures.get(username, (0, 0.0))
        if locked_until > now:
            raise InvalidError('Too many wrong passwords. Wait a few minutes and try again')

        user = UserService.find_by_username(username)
        if user and user.password_hash and check_password_hash(user.password_hash, password or ''):
            _failures.pop(username, None)
            return user

        if len(_failures) >= _MAX_TRACKED:
            _failures.clear()
        wrong += 1
        _failures[username] = (0, now + LOCK_SECONDS) if wrong >= MAX_FAILURES else (wrong, 0.0)
        return None

    @staticmethod
    def for_google(email: Optional[str], name: Optional[str],
                   mentor_emails: Iterable[str] = ()) -> Optional[User]:
        """The user a Google account signs in as, or None if it isn't on the list.

        An address in ``mentor_emails`` (the MENTOR_EMAILS setting) always gets
        in as a mentor, and is added on first sign-in: that is how the first
        mentor arrives, and why mentors can't lock everyone out.
        """
        email = _clean(email)
        if not email:
            return None
        user = UserService.find_by_email(email)
        if email in mentor_emails:
            if user is None:
                return UserService.create(name or email, email=email, is_mentor=True)
            if not user.is_mentor:
                user.is_mentor = True
                db.session.commit()
        return user

    @staticmethod
    def _hash(password: str) -> str:
        if len(password or '') < MIN_PASSWORD_LENGTH:
            raise InvalidError(f'A password needs at least {MIN_PASSWORD_LENGTH} characters')
        return generate_password_hash(password)
