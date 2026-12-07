"""Main routes - home, login, logout."""
from itertools import groupby

from flask import Blueprint, make_response, render_template, request, redirect, url_for, flash

from web.auth import login_required, authenticate, logout as auth_logout
from web.ops.web_adapter import run_web_op

main_bp = Blueprint('main', __name__)

# Remembers which season the home screen was last switched to
SEASON_COOKIE = 'season'
SEASON_COOKIE_AGE = 60 * 60 * 24 * 365


def _selected_season(seasons):
    """The season to show: the one asked for, else the one last chosen, else the current one."""
    known = {season.id for season in seasons.seasons}
    for choice in (request.args.get('season'), request.cookies.get(SEASON_COOKIE)):
        if choice and choice.isdigit() and int(choice) in known:
            return int(choice)
    return seasons.current_season_id


@main_bp.route('/')
@login_required
def index():
    """Home page - the parts of one season, grouped by category."""
    seasons = run_web_op('list_seasons')
    season_id = _selected_season(seasons)
    parts = run_web_op('list_parts', {'season_id': season_id}).parts if season_id else []

    response = make_response(render_template(
        'index.html',
        seasons=seasons.seasons,
        season=next((season for season in seasons.seasons if season.id == season_id), None),
        # list_parts orders by category, so each category's parts are together
        categories=[(category, list(group))
                    for category, group in groupby(parts, key=lambda part: part.category.name)],
        all_categories=run_web_op('list_categories').categories,
        materials=run_web_op('list_materials').materials,
    ))
    if request.args.get('season') and season_id:
        response.set_cookie(SEASON_COOKIE, str(season_id), max_age=SEASON_COOKIE_AGE,
                            samesite='Lax')
    return response


@main_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login page."""
    if request.method == 'POST':
        password = request.form.get('password', '')
        if authenticate(password):
            next_url = request.args.get('next') or url_for('main.index')
            return redirect(next_url)
        flash('Invalid password', 'error')
    return render_template('login.html')


@main_bp.route('/logout')
def logout():
    """Logout and redirect to login."""
    auth_logout()
    return redirect(url_for('main.login'))
