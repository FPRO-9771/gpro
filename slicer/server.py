"""The slicer's two addresses: POST /slice, and POST /convert for a STEP file. See
docs/architecture/README-PRINTING.md.

Only Python's own library, but for reading STEP files (slicer/requirements.txt). It has no sign-in: on
Cloud Run only GPRO's service account may call it.
"""
import base64
import binascii
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from slicer.slicing import SliceError, slice_model
from slicer.step import convert

MOST_BYTES = 31 * 1024 * 1024      # Cloud Run takes no more than 32 MiB
_one_at_a_time = threading.Lock()


def answer(body: bytes) -> tuple:
    """The status and JSON for the body of a request to slice."""
    try:
        asked = json.loads(body)
        model = base64.b64decode(asked['model'], validate=True)
        choices = {'strength': str(asked['strength']), 'filament': str(asked['filament']),
                   'copies': int(asked.get('copies', 1)), 'orient': bool(asked.get('orient', True))}
    except (ValueError, KeyError, TypeError, binascii.Error):
        return 400, {'error': 'That is not a request to slice something.'}
    try:
        with _one_at_a_time:
            made = slice_model(model, **choices)
    except SliceError as error:
        return 422, {'error': str(error)}
    return 200, {**made, 'file': base64.b64encode(made['file']).decode()}


def answer_convert(body: bytes) -> tuple:
    """The status and JSON for the body of a request to convert a STEP file."""
    try:
        step = base64.b64decode(json.loads(body)['model'], validate=True)
    except (ValueError, KeyError, TypeError, binascii.Error):
        return 400, {'error': 'That is not a request to convert something.'}
    try:
        with _one_at_a_time:
            return 200, {'file': base64.b64encode(convert(step)).decode()}
    except SliceError as error:
        return 422, {'error': str(error)}


ANSWERS = {'/slice': answer, '/convert': answer_convert}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._send(200, {'ok': True})

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        if self.path not in ANSWERS:
            return self._send(404, {'error': 'Not found'})
        if not 0 < length <= MOST_BYTES:
            return self._send(413, {'error': 'That model is too big.'})
        try:
            status, data = ANSWERS[self.path](self.rfile.read(length))
        except Exception as error:      # one bad model must not stop the service
            print('Slicing failed:', repr(error), flush=True)
            status, data = 500, {'error': 'The slicer failed.'}
        self._send(status, data)

    def _send(self, status, data):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 8080))
    print(f'Slicer listening on {port}', flush=True)
    ThreadingHTTPServer(('', port), Handler).serve_forever()
