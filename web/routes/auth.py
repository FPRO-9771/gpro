"""Sign-in routes: login (password and Google), logout, and a user's own password."""
from urllib.parse import urlencode

from flask import Blueprint, flash, redirect, render_template, request, url_for

from web import auth
from web.ops.web_adapter import flash_op, form_data
from web.routes.oauth import public_url

# Opens Claude's "Add custom connector" box with the name and address filled in
CLAUDE_ADD_CONNECTOR_URL = 'https://claude.ai/customize/connectors'

auth_bp = Blueprint('auth', __name__)


def _back_to_login(message, next_url=None):
    flash(message, 'error')
    return redirect(url_for('auth.login', next=next_url))


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login page, and signing in with a username and password."""
    next_url = request.args.get('next')
    if auth.current_user():
        return redirect(auth.safe_next(next_url))
    if request.method == 'POST':
        problem = auth.password_sign_in(
            request.form.get('username', ''), request.form.get('password', ''))
        if problem is None:
            return redirect(auth.safe_next(next_url))
        flash(problem, 'error')
    return render_template('login.html', next_url=next_url, google_enabled=auth.google_enabled())


@auth_bp.route('/login/google')
def google():
    """Send the person to Google to say who they are."""
    next_url = request.args.get('next')
    if not auth.google_enabled():
        return _back_to_login('Google sign-in is not set up on this site', next_url)
    return redirect(auth.google_sign_in_url(next_url))


@auth_bp.route('/login/google/callback')
def google_callback():
    """Where Google sends the person back to."""
    next_url, problem = auth.finish_google_sign_in(
        request.args.get('state'), request.args.get('code'))
    if problem:
        return _back_to_login(problem)
    return redirect(next_url)


@auth_bp.route('/logout')
def logout():
    """Sign out and go to the login page."""
    auth.sign_out()
    return redirect(url_for('auth.login'))


@auth_bp.route('/account')
@auth.login_required
def account():
    """The signed-in user's own account, and how to add GPRO to Claude."""
    mcp_url = public_url('/mcp')
    return render_template(
        'account.html', mcp_url=mcp_url,
        claude_url=CLAUDE_ADD_CONNECTOR_URL + '?' + urlencode({
            'modal': 'add-custom-connector', 'connectorName': 'GPRO', 'connectorUrl': mcp_url}))


@auth_bp.route('/account/password', methods=['POST'])
@auth.login_required
def change_password():
    """Change the signed-in user's own password."""
    flash_op('change_password', form_data(['current_password', 'new_password']), 'Password changed')
    return redirect(url_for('auth.account'))
