"""Who is signed in, what they may do, and the gates on routes.

People sign in at fpro.team, which keeps the one list of people. GPRO has no
list of its own: web/fpro_sign_in.py (a copy; see its first lines) finds out
who somebody is, and this file works out from what they are on the team
whether they may use GPRO and whether they count as a mentor here.
"""
from dataclasses import dataclass
from functools import wraps
from typing import Optional

from flask import current_app, flash, has_request_context, redirect, render_template, request, url_for

from web.fpro_sign_in import current_person
from web.utils.responses import error_response

# The parts on either team that work on robots, as fpro.team calls them
WORKS = {'member', 'mentor', 'coach'}
LEADS = {'mentor', 'coach'}


@dataclass(frozen=True)
class User:
    """Someone who may use GPRO. `id` is fpro.team's, and never changes."""
    id: str
    name: str
    is_mentor: bool = False


def user_from(person: Optional[dict]) -> Optional[User]:
    """The user a person from fpro.team is here, or None if they may not use
    GPRO: a parent or a fan, for one, because its settings run a real machine.

    Mentors change printers and Onshape limits. A student can be a mentor of
    the younger team, so only an adult's part counts; a student who should be
    one here is made an admin on fpro.team.
    """
    if not person:
        return None
    parts = {org['part'] for org in person['orgs'].values()}
    if not person['admin'] and not parts & WORKS:
        return None
    leads = person['kind'] == 'adult' and bool(parts & LEADS)
    return User(person['id'], person['name'], is_mentor=person['admin'] or leads)


def current_user() -> Optional[User]:
    """The signed-in user, or None (also outside a request, e.g. a command)."""
    return user_from(current_person()) if has_request_context() else None



def fpro_url() -> str:
    """fpro.team's address, where people change their own details."""
    return current_app.config['FPRO_URL']


# --- Gates ---

def login_required(f):
    """Require a signed-in user. Pages go to sign in; API calls get a 401."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if current_user() is None:
            return ask_who()
        return f(*args, **kwargs)
    return decorated_function


def mentor_required(f):
    """Require a signed-in mentor, for the pages only mentors use.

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


def ask_who():
    """The answer to someone who is not a user: sign in, or, if they have and
    may not use GPRO, a page that says so (sending them again would never end)."""
    person = current_person()
    if request.blueprint == 'api':
        if person:
            return error_response('You are not on a team that uses GPRO.', 403, code='denied')
        return error_response(
            'You have been signed out. Sign in again in another tab, then try again.',
            401, code='signed_out')
    if person:
        return render_template('not_on_a_team.html', name=person['name']), 403
    # Come back to the page that was asked for; after a form post, to the home page
    target = request.full_path.rstrip('?') if request.method == 'GET' else None
    return redirect(url_for('fpro_sign_in.sign_in', next=target))
