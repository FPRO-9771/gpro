"""The signed-in person's own page. Signing in and out is web/fpro_sign_in.py."""
from urllib.parse import urlencode

from flask import Blueprint, redirect, render_template, url_for

from web import auth
from web.routes.oauth import public_url

# Opens Claude's "Add custom connector" box with the name and address filled in
CLAUDE_ADD_CONNECTOR_URL = 'https://claude.ai/customize/connectors'

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login')
def login():
    """Where signing in was until January 2027, for bookmarks."""
    return redirect(url_for('fpro_sign_in.sign_in'))


@auth_bp.route('/account')
@auth.login_required
def account():
    """Who you are signed in as, and how to add GPRO to Claude."""
    mcp_url = public_url('/mcp')
    return render_template(
        'account.html', mcp_url=mcp_url, fpro_url=auth.fpro_url(),
        claude_url=CLAUDE_ADD_CONNECTOR_URL + '?' + urlencode({
            'modal': 'add-custom-connector', 'connectorName': 'GPRO', 'connectorUrl': mcp_url}))
