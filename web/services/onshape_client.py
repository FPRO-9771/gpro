"""The one place that calls Onshape.

ROUGH TEST (plans/onshape-import.md). Every successful call comes off a yearly
allowance, so responses are kept on disk and reused, and each call is logged.
"""
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Dict, Optional

import requests
from dotenv import load_dotenv

from web.services.errors import ConflictError, InvalidError

API = 'https://cad.onshape.com/api/v17'
load_dotenv()
# Where everything read is kept. On a host whose disk doesn't last (Cloud Run) it has to be
# somewhere that does, or every restart spends the calls again.
SAVE_DIR = Path(os.environ.get('ONSHAPE_SAVE_DIR')
                or Path(__file__).resolve().parents[2] / 'output' / 'onshape')

ERRORS = {
    401: 'Onshape did not accept the API key.',
    402: "The account's yearly Onshape call limit is used up.",
    403: 'The Onshape API key is not allowed to read that.',
    404: "Not found in Onshape. Check that the key's owner can open it.",
    429: 'Too many Onshape calls in a short time. Wait a minute and try again.',
}


class OnshapeClient:
    """Reads from Onshape with the API key in the environment."""

    @staticmethod
    def get(url: str, params: Optional[Dict] = None, accept: str = 'application/json',
            timeout: int = 60) -> bytes:
        """One call. ``url`` is a path under the API, or a full Onshape API address."""
        load_dotenv()
        keys = os.environ.get('ONSHAPE_ACCESS_KEY'), os.environ.get('ONSHAPE_SECRET_KEY')
        if not all(keys):
            raise InvalidError('ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY are not set.')
        if url.startswith('/'):
            url = API + url
        # The key goes to this address, so it has to be Onshape's
        if not url.startswith('https://cad.onshape.com/api/'):
            raise InvalidError('That is not an Onshape address.')
        try:
            response = requests.get(url, params=params, auth=keys,
                                    headers={'Accept': accept}, timeout=timeout)
        except requests.RequestException:
            raise ConflictError('Could not reach Onshape. Try again in a minute.')
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        with open(SAVE_DIR / 'calls.log', 'a') as log:
            log.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {response.status_code} {url}\n')
        if not response.ok:
            raise ConflictError(ERRORS.get(
                response.status_code, f'Onshape refused the request ({response.status_code}).'))
        return response.content

    @staticmethod
    def body_details_path(did: str, wvm: str, wvmid: str, eid: str,
                          configuration: str = '') -> Path:
        """Where a Part Studio's geometry is kept."""
        name = f'{did[:8]}-{wvm}{wvmid[:8]}-{eid[:8]}'
        if configuration:
            name += '-' + hashlib.sha256(configuration.encode()).hexdigest()[:8]
        return SAVE_DIR / f'{name}.json'

    @staticmethod
    def forget(did: str) -> None:
        """Drop a document's saved geometry, so it is read again when next needed."""
        for file in SAVE_DIR.glob(f'{did[:8]}-[wvm]*.json'):
            file.unlink()

    @staticmethod
    def body_details(did: str, wvm: str, wvmid: str, eid: str, configuration: str = '',
                     refresh: bool = False) -> Dict:
        """The geometry of every part in a Part Studio: saved, or one call."""
        path = OnshapeClient.body_details_path(did, wvm, wvmid, eid, configuration)
        if path.exists() and not refresh:
            return json.loads(path.read_text())
        params = {'includeGeometricData': 'true'}
        if configuration:
            params['configuration'] = configuration
        content = OnshapeClient.get(
            f'/partstudios/d/{did}/{wvm}/{wvmid}/e/{eid}/bodydetails', params)
        path.write_bytes(content)
        return json.loads(content)
