"""Main routes - the parts page's In GPRO tab, and its search."""
from flask import Blueprint, make_response, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops.web_adapter import run_web_op
from web.routes.parts_page import (
    SEASON_COOKIE, by_category, onshape_tabs, onshape_urls, page_frame, printed_parts
)

main_bp = Blueprint('main', __name__)

SEASON_COOKIE_AGE = 60 * 60 * 24 * 365
MOST_ONSHAPE_RESULTS = 50


@main_bp.route('/')
@login_required
def index():
    """Home page - the parts of one season, grouped by category."""
    frame = page_frame()
    response = make_response(render_template(
        'index.html', **frame, categories=by_category(frame['parts']),
        onshape_urls=onshape_urls()))
    if request.args.get('season') and frame['season']:
        response.set_cookie(SEASON_COOKIE, str(frame['season'].id), max_age=SEASON_COOKIE_AGE,
                            samesite='Lax')
    return response


@main_bp.route('/search')
@login_required
def search():
    """Parts in GPRO, of any season, and in Onshape that match every word. With ``fragment``,
    only the results, for the box to show while someone types."""
    query = request.args.get('q', '').strip()[:200]
    if not query:
        return redirect(url_for('main.index'))
    frame = page_frame()
    listing = run_web_op('browse_onshape', {'query': query})

    # A part that is in both is shown once, in GPRO, whichever of its names matched
    linked = {part.id for found in listing.parts for part in found.gpro_parts}
    words = query.lower().split()
    shown = frame['season']
    seasons, prints = [], []
    for season in sorted(frame['seasons'], key=lambda season: season != shown):
        parts = (frame['parts'] if season == shown
                 else run_web_op('list_parts', {'season_id': season.id}).parts)
        parts = [part for part in parts if part.id in linked
                 or all(word in part.name.lower() for word in words)]
        if parts:
            seasons.append((season, by_category(parts)))
        prints += [part for part in (frame['prints'] if season == shown
                                         else printed_parts(season))
                   if all(word in part.name.lower() for word in words)]

    tabs = onshape_tabs([part for part in listing.parts if not part.gpro_parts])
    tabs.sort(key=lambda tab: tab['bought'])
    results = {
        'query': query, 'found_seasons': seasons, 'onshape_urls': onshape_urls(), 'prints': prints,
        'gpro_count': len(prints) + sum(
            len(parts) for _, groups in seasons for _, parts in groups),
        'tabs': tabs[:MOST_ONSHAPE_RESULTS], 'more_tabs': len(tabs[MOST_ONSHAPE_RESULTS:]),
        # A document with one part is that part's row
        'documents': [document for document in listing.documents if document.part_count != 1],
    }
    template = '_search_results.html' if 'fragment' in request.args else 'search.html'
    return render_template(template, **{**frame, **results})
