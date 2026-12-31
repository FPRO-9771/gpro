"""The signed-in person's own page. Signing in and out is web/fpro_sign_in.py."""

from flask import Blueprint, redirect, render_template, url_for

from web import auth

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login')
def login():
    """Where signing in was until January 2027, for bookmarks."""
    return redirect(url_for('fpro_sign_in.sign_in'))


@auth_bp.route('/account')
@auth.login_required
def account():
    """Who you are signed in as, and the way to add GPRO to Claude. The steps are
    on fpro.team, once for all the team's sites (fpro-website, docs/patterns.md)."""
    fpro_url = auth.fpro_url()
    return render_template('account.html', fpro_url=fpro_url, connect_url=fpro_url + '/connect')
