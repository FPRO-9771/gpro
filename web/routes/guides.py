"""The team's guides, open to anyone: no signing in, so a new member or any Claude can read them.

``/guides`` and ``/guides/<name>`` are pages; the same with ``.md`` is plain Markdown.
"""
from flask import Blueprint, Response, abort, render_template

from web.ops import OpNotFound
from web.ops.web_adapter import run_web_op
from web.utils.markdown_page import as_html

guides_bp = Blueprint('guides', __name__)

# The guide people download and give to Claude at the start of a chat
START = 'start-here'
START_FILE = 'FPRO-GPRO.md'

# How the page sorts the guides under the start file, by who they are for: heading, icon, what to expect
GROUPS = {
    'team': ('For you', 'bi-person', 'Things you do yourself, step by step.'),
    'shop': ('Sizes and standards', 'bi-rulers', 'Look up a size. Claude uses these too, for anything you leave out.'),
    'robot': ('Designing a whole robot', 'bi-robot',
              'For a project with many parts and several people: the order to work in, and the build guide.'),
    'claude': ('What Claude reads', 'bi-stars',
               'Claude opens these by itself, so you never have to. Read them to see how it works.'),
}


@guides_bp.context_processor
def _shared():
    return {'groups': GROUPS, 'start_name': START, 'start_file': START_FILE}


def _markdown(text: str) -> Response:
    return Response(text, mimetype='text/markdown')


def _guide(name: str):
    try:
        return run_web_op('read_guide', {'name': name})
    except OpNotFound:
        abort(404)


@guides_bp.route('/')
def index():
    return render_template('guides/index.html', listing=run_web_op('list_guides'),
                           start=_guide(START))


@guides_bp.route('/index.md')
def index_markdown():
    """The list as Markdown, for an AI that has only the web address."""
    listing = run_web_op('list_guides')
    rows = [f'- [{guide.title}]({guide.name}.md): {guide.when}' for guide in listing.guides]
    return _markdown('\n'.join(['# FPRO guides', '', listing.intro, '', *rows, '']))


@guides_bp.route('/<name>.md')
def guide_markdown(name):
    return _markdown(_guide(name).markdown)


@guides_bp.route('/<name>')
def guide(name):
    found = _guide(name)
    return render_template('guides/guide.html', guide=found, body=as_html(found.text),
                           guides=run_web_op('list_guides').guides)
