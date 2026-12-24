"""The team's guides, open to anyone: no signing in, so a new member or any Claude can read them.

``/guides`` and ``/guides/<name>`` are pages; the same with ``.md`` is plain Markdown.
"""
from flask import Blueprint, Response, abort, render_template

from web.ops import OpNotFound
from web.ops.web_adapter import run_web_op
from web.utils.markdown_page import as_html

guides_bp = Blueprint('guides', __name__)


def _markdown(text: str) -> Response:
    return Response(text, mimetype='text/markdown')


def _guide(name: str):
    try:
        return run_web_op('read_guide', {'name': name})
    except OpNotFound:
        abort(404)


@guides_bp.route('/')
def index():
    return render_template('guides/index.html', listing=run_web_op('list_guides'))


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
