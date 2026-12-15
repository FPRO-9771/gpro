"""Signing in: who the current user is, and the gates on routes.

A user signs in with Google or with a username and password (web/models.py,
User). The session cookie holds only the user's id, and every request looks
the user up again, so someone removed from the list is out at once.
"""
import hmac
import secrets
from functools import wraps
from typing import Optional
from urllib.parse import urlsplit

from flask import current_app, flash, has_request_context, redirect, request, session, url_for

from machine.report import KEY_HEADER

from web.models import User
from web.services.errors import ServiceError
from web.services.google_service import GoogleService
from web.services.user_service import UserService
from web.utils.responses import error_response

_USER = 'user_id'
_GOOGLE = 'google_sign_in'
_BY_KEY = 'gpro.by_machine_key'   # marks a request that came with the machine key


# --- Who is signed in ---

def current_user() -> Optional[User]:
    """The signed-in user, or None (also outside a request, e.g. a command)."""
    return UserService.get(session.get(_USER)) if has_request_context() else None


def sign_in(user: User) -> None:
    session.clear()
    session[_USER] = user.id
    session.permanent = True  # lasts PERMANENT_SESSION_LIFETIME, not just this browser window


def sign_out() -> None:
    session.clear()


# --- Gates ---

def login_required(f):
    """Require a signed-in user. Pages go to the login page; API calls get a 401."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user() is None:
            return _signed_out()
        return f(*args, **kwargs)
    return decorated_function


def mentor_required(f):
    """Require a signed-in mentor, for the pages that manage users.

    The ops behind those pages check again (``mentor_only`` in web/ops), so
    this only decides which page a non-mentor sees.
    """
    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):
        if not current_user().is_mentor:
            flash('Only a mentor can do that', 'error')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return decorated_function


def login_or_machine_key(f):
    """Require a signed-in user, or the machine key in place of one.

    Only for the op API. A request that carries the key is the machine agent's
    whoever else is signed in, and the op funnel then lets it run only the ops
    the key opens (web/ops/machine_key_ops.py).
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        sent = request.headers.get(KEY_HEADER)
        if sent is None:
            return login_required(f)(*args, **kwargs)
        key = current_app.config.get('MACHINE_KEY')
        if not key or not hmac.compare_digest(sent.encode(), key.encode()):
            return error_response('That is not the machine key', 401, code='bad_machine_key')
        request.environ[_BY_KEY] = True
        return f(*args, **kwargs)
    return decorated_function


def by_machine_key() -> bool:
    """Whether this request came with the machine key instead of a sign-in."""
    return has_request_context() and bool(request.environ.get(_BY_KEY))


def _signed_out():
    if request.blueprint == 'api':
        return error_response(
            'You have been signed out. Sign in again in another tab, then try again.',
            401, code='signed_out')
    # Come back to the page that was asked for; after a form post, to the home page
    target = request.full_path.rstrip('?') if request.method == 'GET' else None
    return redirect(url_for('auth.login', next=target))


def safe_next(target: Optional[str]) -> str:
    """Where to go after signing in: ``target`` if it is a page on this site,
    else the home page. Anything naming another site is ignored."""
    if target and target.startswith('/') and not target.startswith(('//', '/\\')):
        parts = urlsplit(target)
        if not parts.scheme and not parts.netloc:
            return target
    return url_for('main.index')


# --- Signing in with a password ---

def password_sign_in(username: str, password: str) -> Optional[str]:
    """Sign in with a username and password. Returns what went wrong, or None."""
    try:
        user = UserService.check_password(username, password)
    except ServiceError as e:
        return e.message
    if user is None:
        return 'That username and password do not match'
    sign_in(user)
    return None


# --- Signing in with Google ---

def google_enabled() -> bool:
    return GoogleService.configured()


def google_sign_in_url(next_url: Optional[str]) -> str:
    """Google's sign-in page. Remembers a one-time value to check on the way back."""
    state = secrets.token_urlsafe(24)
    session[_GOOGLE] = {'state': state, 'next': next_url}
    return GoogleService.login_url(_google_callback_url(), state)


def finish_google_sign_in(state: Optional[str], code: Optional[str]):
    """Sign in whoever Google sent back.

    Returns (where to go next, what went wrong): one of the two is None.
    """
    started = session.pop(_GOOGLE, None)
    if not started or not state or not hmac.compare_digest(started['state'], state):
        return None, 'That sign-in took too long or was started somewhere else. Try again'
    if not code:
        return None, 'Google sign-in was cancelled'

    profile = GoogleService.profile(code, _google_callback_url())
    if profile is None:
        return None, "Google didn't confirm who you are. Try again"
    user = UserService.find_by_email(profile['email'])
    if user is None:
        return None, f"{profile['email']} is not on GPRO's list. Ask a mentor to add you"
    sign_in(user)
    return safe_next(started.get('next')), None


def _google_callback_url() -> str:
    return url_for('auth.google_callback', _external=True)
