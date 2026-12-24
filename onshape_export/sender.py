"""The only file that talks to Onshape: makes documents and tabs, sends features, places parts.

Needs an API key that can write. Every call comes off the yearly allowance, and goes
through GPRO's own Onshape client, which signs it and writes it down.
"""
import json
import re
from typing import Dict, List, NamedTuple, Optional

from web.services.errors import ConflictError, InvalidError
from web.services.onshape_client import OnshapeClient

SITE = 'https://cad.onshape.com'
API = SITE + '/api/v10'         # The version the format was proven with
_URL = re.compile(r'^https://cad\.onshape\.com/documents/([0-9a-f]{24})/w/([0-9a-f]{24})(?:/e/([0-9a-f]{24}))?')


class Tab(NamedTuple):
    """A place in Onshape: a document's workspace and one of its tabs."""
    document_id: str
    workspace_id: str
    element_id: Optional[str] = None

    @classmethod
    def from_url(cls, url: str) -> 'Tab':
        match = _URL.match(url)
        if not match:
            raise InvalidError(f'Not a link to an Onshape document: {SITE}/documents/.../w/.../e/...')
        return cls(*match.groups())

    @property
    def path(self) -> str:
        return f'/d/{self.document_id}/w/{self.workspace_id}/e/{self.element_id}'

    @property
    def url(self) -> str:
        tab = f'/e/{self.element_id}' if self.element_id else ''
        return f'{SITE}/documents/{self.document_id}/w/{self.workspace_id}{tab}'


def call(method: str, path: str, body: Dict = None) -> Dict:
    return OnshapeClient.request(method, API + path, body=body).json()


def calls_needed(features: List[Dict], new_document: bool) -> int:
    """How many calls an upload takes: a tab, each feature, finding the part, and a new document."""
    return len(features) + 2 + new_document


def create_document(name: str, owner_id: str, folder_id: Optional[str] = None) -> Tab:
    """A new document, not public, owned by a company, in one of its folders or at the
    top. One call. Onshape puts an empty Part Studio and Assembly in it."""
    made = call('POST', '/documents', {
        'name': name, 'isPublic': False, 'ownerId': owner_id, 'ownerType': 1,
        **({'parentId': folder_id} if folder_id else {})})
    tab = Tab(made['id'], made['defaultWorkspace']['id'])
    if (made.get('owner') or {}).get('id') != owner_id:
        raise ConflictError(f'Onshape put the new document somewhere else. Delete it: {tab.url}')
    return tab


def create_tab(tab: Tab, name: str) -> Tab:
    """A new, empty Part Studio in the same document. One call."""
    made = call('POST', f'/partstudios/d/{tab.document_id}/w/{tab.workspace_id}', {'name': name})
    return tab._replace(element_id=made['id'])


def send_features(tab: Tab, features: List[Dict]) -> None:
    """
    Add features to a Part Studio, in order. One call each.

    Raises:
        ConflictError: If Onshape can't build one. It, and those before it, stay in the tab
    """
    ids = {}
    for feature in features:
        text = json.dumps(feature)
        for name, feature_id in ids.items():
            text = text.replace('{{' + name + '}}', feature_id)
        result = call('POST', f'/partstudios{tab.path}/features', json.loads(text))
        name, status = feature['feature']['name'], result['featureState']['featureStatus']
        if status != 'OK':
            raise ConflictError(f'Onshape could not build "{name}" ({status}). Look at {tab.url}')
        ids[name] = result['feature']['featureId']


def find_part(tab: Tab) -> Dict:
    """The one part in a tab, as Onshape lists it: 'partId', 'microversionId' (the state it
    was read in) and more. One call."""
    parts = call('GET', f'/parts{tab.path}')
    if len(parts) != 1:
        raise ConflictError(f'Onshape made {len(parts)} parts where there should be one.')
    return parts[0]


def place_parts(tab: Tab, groups: List[Dict]) -> None:
    """Put parts in an assembly, each group at its own position. One call."""
    call('POST', f'/assemblies{tab.path}/transformedinstances', {'transformGroups': groups})
