"""What the pages that share templates/parts_base.html have in common: the In GPRO tab
(main.py), the In Onshape tab (onshape.py) and the search over both (main.py)."""
import re
from itertools import groupby

from flask import request

from web.ops.web_adapter import run_web_op

# Remembers which season the parts page was last switched to
SEASON_COOKIE = 'season'

# The name Onshape gives a part nobody has named
_UNNAMED = re.compile(r'^Part \d+$')


def _selected_season(seasons):
    """The season to show: the one asked for, else the one last chosen, else the current one."""
    known = {season.id for season in seasons.seasons}
    for choice in (request.args.get('season'), request.cookies.get(SEASON_COOKIE)):
        if choice and choice.isdigit() and int(choice) in known:
            return int(choice)
    return seasons.current_season_id


def page_frame():
    """What parts_base.html needs: the seasons, the one shown and its parts, and the lists
    for the New Part form."""
    seasons = run_web_op('list_seasons')
    season_id = _selected_season(seasons)
    season = next((season for season in seasons.seasons if season.id == season_id), None)
    return {
        'seasons': seasons.seasons,
        'season': season,
        'prints': printed_parts(season),
        'parts': run_web_op('list_parts', {'season_id': season_id}).parts if season_id else [],
        'all_categories': run_web_op('list_categories').categories,
        'materials': run_web_op('list_materials').materials,
    }


def by_category(parts):
    """(category, its parts) for each category. list_parts orders by category, so each
    category's parts are together."""
    return [(category, list(group))
            for category, group in groupby(parts, key=lambda part: part.category.name)]


def onshape_urls():
    """Where each part that is in Onshape is there, by part id."""
    return {link.part_id: link.url for link in run_web_op('list_onshape_links').links
            if link.finished}


def printed_parts(season):
    """A season's parts to be 3D printed."""
    return run_web_op('list_printed_parts', {'season_id': season.id}).parts if season else []


def onshape_tabs(parts):
    """Onshape parts grouped by the tab they are in, by title: one row each on the page.
    A tab is bought if everything in it is. Its ``part_name`` is its one part's, if that adds
    anything to the title."""
    tabs = {}
    for part in parts:
        tabs.setdefault(part.element_id, []).append(part)
    return sorted(({
        'id': element_id, 'title': group[0].title, 'document': group[0].document, 'parts': group,
        'bought': all(part.bought for part in group),
        'folder': group[0].tab_folder,
        'part_name': '' if _UNNAMED.match(group[0].name) or group[0].name == group[0].title
                     else group[0].name,
        'picture': next((part for part in group if part.has_thumbnail), group[0]),
    } for element_id, group in tabs.items()), key=lambda tab: tab['title'].lower())
