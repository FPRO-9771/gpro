"""Addresses people type or paste: a project's links, and the pages of things to buy."""
from urllib.parse import urlsplit

from web.services.errors import InvalidError


def check(url: str) -> str:
    """The address, tidied. Only web pages: anything else, such as javascript:, would run or
    open something when it is clicked."""
    url = url.strip()
    if not site(url):
        raise InvalidError('A link has to be a whole web address, starting with https://')
    return url


def site(url: str) -> str:
    """Which site a web address is on, e.g. 'andymark.com', or '' if it isn't one."""
    try:
        parts = urlsplit(url.strip())
        host = parts.hostname or ''
    except ValueError:
        return ''
    return host.removeprefix('www.') if parts.scheme in ('http', 'https') else ''
