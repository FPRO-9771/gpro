"""Markdown files of our own, shown as part of a page."""
import re

import markdown

_FILE_LINK = re.compile(r'(<a href=")([a-z-]+)\.md(["#])')


def as_html(text: str) -> str:
    """HTML of Markdown that is trusted: any HTML in it is kept. A link to another file
    beside it goes to that file's page."""
    html = markdown.markdown(text, extensions=['tables', 'sane_lists', 'toc'])
    html = _FILE_LINK.sub(r'\1\2\3', html)
    return html.replace('<table>', '<div class="table-responsive"><table class="table">'
                        ).replace('</table>', '</table></div>')
