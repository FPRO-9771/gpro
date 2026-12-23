"""The only file that talks to Onshape: makes documents and tabs, sends features, places parts.

Needs an API key that can write. Every call comes off the yearly allowance and
is logged with the import's, in output/onshape/calls.log.
"""
import json
import os
import re
import time
from typing import Dict, List, NamedTuple, Optional, Tuple

import requests
from dotenv import load_dotenv

from web.services.errors import ConflictError, InvalidError
from web.services.onshape_client import ERRORS, SAVE_DIR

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
    load_dotenv()
    keys = os.environ.get('ONSHAPE_ACCESS_KEY'), os.environ.get('ONSHAPE_SECRET_KEY')
    if not all(keys):
        raise InvalidError('ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY are not set.')
    try:
        response = requests.request(method, API + path, json=body, auth=keys, timeout=60,
                                    headers={'Accept': 'application/json'})
    except requests.RequestException:
        raise ConflictError('Could not reach Onshape. Try again in a minute.')
    SAVE_DIR.mkdir(parents=True, exist_ok=True)
    with open(SAVE_DIR / 'calls.log', 'a') as log:
        log.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {response.status_code} {method} {API}{path}\n')
    if not response.ok:
        reason = ERRORS.get(response.status_code, f'Onshape refused the request ({response.status_code}).')
        raise ConflictError(f'{reason} {response.text[:500]}')
    return response.json()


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


def find_part(tab: Tab) -> Tuple[str, str]:
    """The id of the one part in a tab, and the state (microversion) it was read in. One call."""
    parts = call('GET', f'/parts{tab.path}')
    if len(parts) != 1:
        raise ConflictError(f'Onshape made {len(parts)} parts where there should be one.')
    return parts[0]['partId'], parts[0]['microversionId']


def place_parts(tab: Tab, groups: List[Dict]) -> None:
    """Put parts in an assembly, each group at its own position. One call."""
    call('POST', f'/assemblies{tab.path}/transformedinstances', {'transformGroups': groups})
