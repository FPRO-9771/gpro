"""The one place that calls Onshape.

Every successful call comes off a yearly allowance, so responses are kept on disk and
reused, and each call is written down with who it was for (web/services/onshape_usage.py).

Requests are signed: the secret key itself is never sent.
https://onshape-public.github.io/docs/auth/apikeys/
"""
import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from email.utils import formatdate
from pathlib import Path
from typing import Dict, Optional, Tuple
from urllib.parse import quote, urljoin, urlsplit

import requests
from dotenv import load_dotenv

from web.services.errors import ConflictError, InvalidError
from web.services.onshape_usage import OnshapeUsage

SITE = 'https://cad.onshape.com'
API = SITE + '/api/v17'
MAX_REDIRECTS = 5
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


def _keys() -> Tuple[str, str]:
    load_dotenv()
    keys = os.environ.get('ONSHAPE_ACCESS_KEY'), os.environ.get('ONSHAPE_SECRET_KEY')
    if not all(keys):
        raise InvalidError('ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY are not set.')
    return keys


def signature(method: str, url: str, nonce: str, date: str, content_type: str,
              access_key: str, secret_key: str) -> str:
    """The Authorization header for one request, by Onshape's recipe."""
    parts = urlsplit(url)
    text = '\n'.join([method, nonce, date, content_type, parts.path, parts.query, '']).lower()
    digest = hmac.new(secret_key.encode(), text.encode(), hashlib.sha256).digest()
    return f'On {access_key}:HmacSHA256:{base64.b64encode(digest).decode()}'


def _is_onshape(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == 'https' and (parts.hostname or '').endswith('.onshape.com')


class OnshapeClient:
    """Talks to Onshape with the API key in the environment."""

    @staticmethod
    def request(method: str, url: str, params: Optional[Dict] = None, body: Optional[Dict] = None,
                accept: str = 'application/json', timeout: int = 60) -> requests.Response:
        """One call. ``url`` is a path under the API, or a full Onshape API address.

        Raises:
            ConflictError: If Onshape can't be reached, or refuses
        """
        keys = _keys()
        if url.startswith('/'):
            url = API + url
        # The key is used for this address, so it has to be Onshape's
        if not url.startswith(f'{SITE}/api/'):
            raise InvalidError('That is not an Onshape address.')
        prepared = requests.Request(method, url, params=params, json=body).prepare()
        try:
            with requests.Session() as session:
                for _ in range(MAX_REDIRECTS + 1):
                    ours = _is_onshape(prepared.url)
                    prepared.headers.update({'Accept': accept, 'Content-Type': 'application/json'})
                    prepared.headers.pop('Authorization', None)
                    if ours:
                        # Each redirect is signed again. Anywhere else gets no signature
                        nonce, date = secrets.token_hex(16), formatdate(usegmt=True)
                        prepared.headers.update({'On-Nonce': nonce, 'Date': date, 'Authorization': signature(
                            method, prepared.url, nonce, date, 'application/json', *keys)})
                    response = session.send(prepared, timeout=timeout, allow_redirects=False)
                    if ours:
                        OnshapeClient._record(method, prepared.url, response.status_code)
                    if not response.is_redirect:
                        break
                    target = urljoin(prepared.url, response.headers['Location'])
                    if not target.startswith('https://'):
                        raise ConflictError('Onshape sent GPRO to an address that is not secure.')
                    prepared.prepare_url(target, None)
                    prepared.headers.pop('Host', None)
                else:
                    raise ConflictError('Onshape kept sending GPRO somewhere else.')
        except requests.RequestException:
            raise ConflictError('Could not reach Onshape. Try again in a minute.')
        if not response.ok:
            reason = ERRORS.get(
                response.status_code, f'Onshape refused the request ({response.status_code}).')
            # What was wrong with something sent is worth knowing
            raise ConflictError(f'{reason} {response.text[:500]}'.strip() if body is not None else reason)
        return response

    @staticmethod
    def _record(method: str, url: str, status: int) -> None:
        path = urlsplit(url).path
        if OnshapeUsage.can_record():
            OnshapeUsage.record(method, path, status)
            return
        SAVE_DIR.mkdir(parents=True, exist_ok=True)     # a script, run without the app
        with open(SAVE_DIR / 'calls.log', 'a') as log:
            log.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {status} {method} {path}\n')

    @staticmethod
    def get(url: str, params: Optional[Dict] = None, accept: str = 'application/json',
            timeout: int = 60) -> bytes:
        return OnshapeClient.request('GET', url, params, accept=accept, timeout=timeout).content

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
        OnshapeUsage.require(1)
        params = {'includeGeometricData': 'true'}
        if configuration:
            params['configuration'] = configuration
        content = OnshapeClient.get(
            f'/partstudios/d/{did}/{wvm}/{wvmid}/e/{eid}/bodydetails', params)
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return json.loads(content)

    @staticmethod
    def model(did: str, wvm: str, wvmid: str, eid: str, part_id: str) -> bytes:
        """One part as a binary STL. An STL doesn't say its units, and everything that
        prints takes them as millimeters."""
        return OnshapeClient.get(
            f'/parts/d/{did}/{wvm}/{wvmid}/e/{eid}/partid/{quote(part_id, safe="")}/stl',
            {'mode': 'binary', 'grouping': 'true', 'scale': '1', 'units': 'millimeter'},
            accept='*/*', timeout=120)

    @staticmethod
    def models(did: str, wvm: str, wvmid: str, eid: str) -> bytes:
        """Every part in a Part Studio, for the same calls as one: a zip of binary STLs in
        millimeters, each named 'Part Studio - Part.stl'."""
        return OnshapeClient.get(
            f'/partstudios/d/{did}/{wvm}/{wvmid}/e/{eid}/stl',
            {'mode': 'binary', 'grouping': 'false', 'scale': '1', 'units': 'millimeter'},
            accept='*/*', timeout=300)
