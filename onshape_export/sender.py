"""The only file that talks to Onshape: makes documents and tabs, sends features, places parts.

Needs an API key that can write. Every call comes off the yearly allowance, and goes
through GPRO's own Onshape client, which signs it and writes it down.
"""
import json
import re
from typing import Callable, Dict, List, NamedTuple, Optional

from onshape_export.changes import Change
from web.services.errors import ConflictError, InvalidError
from web.services.onshape_client import OnshapeClient

SITE = 'https://cad.onshape.com'
API = SITE + '/api/v10'         # The version the format was proven with
NAME = '57f3fb8efa3416c06701d60d'   # Onshape's id for the Name property, the same everywhere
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
    response = OnshapeClient.request(method, API + path, body=body)
    return response.json() if response.content else {}


def calls_needed(features: List[Dict], new_document: bool) -> int:
    """How many calls an upload takes: a tab, each feature, finding the part, naming it, and a
    new document."""
    return len(features) + 3 + new_document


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


def send_features(tab: Tab, features: List[Dict]) -> Dict[str, str]:
    """
    Add features to a Part Studio, in order. One call each.

    Returns:
        The id Onshape gave each, by name

    Raises:
        ConflictError: If Onshape can't build one. It, and those before it, stay in the tab
    """
    ids = {}
    for feature in features:
        name = feature['feature']['name']
        ids[name] = _send(tab, '/features', name, feature, ids)
    return ids


def _send(tab: Tab, where: str, name: str, feature: Dict, ids: Dict[str, str]) -> str:
    """Send one feature, with the ids of the sketches it uses filled in. Returns its id."""
    text = json.dumps(feature)
    for sketch, feature_id in ids.items():
        text = text.replace('{{' + sketch + '}}', feature_id)
    result = call('POST', f'/partstudios{tab.path}{where}', json.loads(text))
    status = result['featureState']['featureStatus']
    if status != 'OK':
        raise ConflictError(f'Onshape could not build "{name}" ({status}). Look at {tab.url}')
    return result['feature']['featureId']


def read_features(tab: Tab) -> Dict:
    """The features of a Part Studio as they are now. One call."""
    return call('GET', f'/partstudios{tab.path}/features')


def change_features(tab: Tab, changes: List[Change], ids: Dict[str, str],
                    done: Callable[[Change, Optional[str]], None]) -> None:
    """
    Make changes to features already in a Part Studio, in order. One call each.

    Args:
        ids: The id of each feature that stays, by the name it will have
        done: Told of each change once Onshape has made it, with the feature's id

    Raises:
        ConflictError: If Onshape can't make one. Those before it are made
    """
    ids = dict(ids)
    for change in changes:
        if change.action == 'delete':
            call('DELETE', f'/partstudios{tab.path}/features/featureid/{change.id}')
        elif change.action == 'replace':
            feature = {**change.feature, 'feature': {**change.feature['feature'], 'featureId': change.id}}
            _send(tab, f'/features/featureid/{change.id}', change.name, feature, ids)
        else:
            ids[change.name] = _send(tab, '/features', change.name, change.feature, ids)
        done(change, ids.get(change.name))


def name_part(tab: Tab, part_id: str, name: str) -> None:
    """Give a part a name. One call."""
    call('POST', f'/metadata{tab.path}/p/{part_id}', {'properties': [{'propertyId': NAME, 'value': name}]})


def name_tab(tab: Tab, name: str) -> None:
    """Give the tab a name. One call."""
    call('POST', f'/metadata{tab.path}', {'properties': [{'propertyId': NAME, 'value': name}]})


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
