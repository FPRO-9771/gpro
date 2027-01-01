"""The one place that calls the slicer (slicer/), which turns a model into a print file, and a
STEP file into a model."""
import base64
import os
from typing import Dict

import requests

from web.services.errors import ConflictError, InvalidError

# Where Google Cloud tells a service who it is
_IDENTITY = ('http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/'
             'default/identity')
TIMEOUT = 300


class SlicerClient:

    @staticmethod
    def _headers(url: str) -> Dict:
        """On Cloud Run only GPRO may call the slicer, so say who is calling. A slicer on
        this computer has no sign-in."""
        if not url.startswith('https://'):
            return {}
        token = requests.get(_IDENTITY, params={'audience': url},
                             headers={'Metadata-Flavor': 'Google'}, timeout=5)
        token.raise_for_status()
        return {'Authorization': f'Bearer {token.text}'}

    @staticmethod
    def slice(model: bytes, strength: str, filament: str, copies: int, orient: bool) -> Dict:
        """The print file ('file'), 'seconds' and 'grams'.

        Raises:
            InvalidError: If the part can't be printed like that
            ConflictError: If there is no slicer, or it can't be reached
        """
        made = SlicerClient._ask('slice', model, strength=strength, filament=filament, copies=copies,
                                 orient=orient)
        return {**made, 'file': base64.b64decode(made['file'])}

    @staticmethod
    def convert(step: bytes) -> bytes:
        """A STEP file as a binary STL in millimeters. Raises as ``slice`` does."""
        return base64.b64decode(SlicerClient._ask('convert', step)['file'])

    @staticmethod
    def _ask(what: str, model: bytes, **choices) -> Dict:
        url = os.environ.get('SLICER_URL', '').rstrip('/')
        if not url:
            raise ConflictError('GPRO has no slicer set up yet (SLICER_URL).')
        try:
            response = requests.post(f'{url}/{what}', timeout=TIMEOUT, headers=SlicerClient._headers(url),
                                     json={'model': base64.b64encode(model).decode(), **choices})
            made = response.json() if response.status_code in (200, 422) else None
        except (requests.RequestException, ValueError):
            made = None
        if made is None:
            raise ConflictError('The slicer did not answer. Try again in a minute.')
        if 'error' in made:
            raise InvalidError(made['error'])
        return made
