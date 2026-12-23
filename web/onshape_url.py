"""Addresses of the team's things on Onshape's own site."""
from typing import Optional

SITE = 'https://cad.onshape.com/documents'


def document_url(document_id: str, workspace_id: str, element_id: Optional[str] = None) -> str:
    """A document, at one of its tabs if ``element_id`` says which."""
    tab = f'/e/{element_id}' if element_id else ''
    return f'{SITE}/{document_id}/w/{workspace_id}{tab}'


def folder_url(folder_id: str) -> str:
    return f'{SITE}?resourceType=folder&nodeId={folder_id}'
