"""Addresses of the team's things on Onshape's own site."""
import re
from typing import Optional

SITE = 'https://cad.onshape.com/documents'
_LINK = re.compile(r'(?:https://)?[\w-]+\.onshape\.com/documents/(?:d/)?([0-9a-f]{24})(?:[/?#]|$)', re.IGNORECASE)


def document_url(document_id: str, workspace_id: str, element_id: Optional[str] = None) -> str:
    """A document, at one of its tabs if ``element_id`` says which."""
    tab = f'/e/{element_id}' if element_id else ''
    return f'{SITE}/{document_id}/w/{workspace_id}{tab}'


def linked_document(link: str) -> Optional[str]:
    """The id of the document a link goes to, whichever of its tabs that is. None if it is no such link."""
    match = _LINK.match(link.strip())
    return match and match[1].lower()


def folder_url(folder_id: str) -> str:
    return f'{SITE}?resourceType=folder&nodeId={folder_id}'
