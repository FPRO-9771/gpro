"""The local API: what a page of the GPRO site, open in this laptop's browser, calls.

    POST /machine/api/ops/<name>    run one op; the same envelopes as the site's /api/ops
    GET  /machine/api/status        the machine's status, once
    GET  /machine/api/events        Server-Sent Events: the status now, then each change

It serves no pages. It listens on this computer only (127.0.0.1), and answers
only to the GPRO site:

- the ``Origin`` of every request must be the site's address, so no other
  website open on the laptop can drive the machine;
- the ``Host`` must be this computer by name or number, so no other name made
  to point here can either;
- the cross-origin answers (CORS) are given to that one origin only;
- a request that changes anything is a ``POST`` with a JSON body.

The standard library's threading server: each request, and each open event
stream, has a thread of its own.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import re
import threading
from typing import Any, Dict, Optional, Tuple

from machine.server.agent import Agent
from machine.server.ops import SOURCE_PAGE
from opcore import OpContext, OpError

log = logging.getLogger(__name__)

API = '/machine/api'
LISTEN_ON = '127.0.0.1'
LOCAL_NAMES = ('localhost', '127.0.0.1')
# The page names itself (its tab) with this header, for the one-driver rule.
CLIENT_HEADER = 'X-GPRO-Client'
_CLIENT_PATTERN = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
MAX_BODY_BYTES = 32 * 1024 * 1024   # a program is the largest thing sent
KEEP_ALIVE_SECONDS = 15.0           # a comment down an idle stream, so it is known alive


class LocalApi:
    """The server. ``port=0`` takes any free port (for tests)."""

    def __init__(self, agent: Agent, port: Optional[int] = None):
        self.agent = agent
        self.origin = _origin(agent.settings.site)
        wanted = agent.settings.port if port is None else port
        self._server = ThreadingHTTPServer((LISTEN_ON, wanted), _handler_for(self))
        self._server.daemon_threads = True
        self.port = self._server.server_address[1]
        self.hosts = tuple(f'{name}:{self.port}' for name in LOCAL_NAMES)
        self._thread: Optional[threading.Thread] = None

    def start(self) -> 'LocalApi':
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._server.serve_forever, kwargs={'poll_interval': 0.05},
                name='local-api', daemon=True)
            self._thread.start()
        return self

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def close(self) -> None:
        """Stop listening. The agent's streams end when the agent is closed."""
        if self._thread is not None:
            self._server.shutdown()
            self._thread.join(timeout=2.0)
        self._server.server_close()


def _origin(address: str) -> str:
    return address.strip().rstrip('/').lower()


class _Refused(Exception):
    """A request that is not answered with what it asked for."""

    def __init__(self, status: int, message: str, code: str):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code


def _handler_for(api: LocalApi):
    agent = api.agent

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        server_version = 'GPROMachineAgent'
        sys_version = ''

        # --- The verbs ---

        def do_OPTIONS(self):
            """The browser's advance check before a POST."""
            self._answer(lambda: self._send(204))

        def do_GET(self):
            self._answer(self._get)

        def do_POST(self):
            self._answer(self._post)

        def _answer(self, respond) -> None:
            try:
                self._check_caller()
            except _Refused as refused:
                # Not our site: no cross-origin answer, so the page cannot read even this
                self.close_connection = True
                self._send_error(refused, cors=False)
                return
            try:
                respond()
            except _Refused as refused:
                self._send_error(refused)
            except OpError as error:
                self._send_json(error.http_status, _error(error.message, error.code,
                                                          error.details))
            except (BrokenPipeError, ConnectionResetError):
                self.close_connection = True
            except Exception:
                log.exception('The local API failed on %s %s', self.command, self.path)
                self._send_json(500, _error('The machine agent hit an unexpected error',
                                            'agent_error'))

        # --- Who may call ---

        def _check_caller(self) -> None:
            if self.headers.get('Host', '').lower() not in api.hosts:
                raise _Refused(403, 'This address is not the machine agent', 'wrong_host')
            if _origin(self.headers.get('Origin', '')) != api.origin:
                raise _Refused(403, 'Only the GPRO site may call the machine agent',
                               'wrong_origin')

        # --- The routes ---

        def _get(self) -> None:
            if self.path == f'{API}/status':
                self._send_json(200, _ok(agent.machine.status().model_dump(mode='json')))
            elif self.path == f'{API}/events':
                self._stream()
            elif self.path.startswith(f'{API}/ops/'):
                raise _Refused(405, 'An op is called with POST', 'method_not_allowed')
            else:
                raise _Refused(404, 'There is nothing at this address', 'not_found')

        def _post(self) -> None:
            if not self.path.startswith(f'{API}/ops/'):
                self._drop_body()
                raise _Refused(404, 'There is nothing at this address', 'not_found')
            name = self.path[len(f'{API}/ops/'):]
            data = self._json_body()
            client = self.headers.get(CLIENT_HEADER)
            if client is not None and not _CLIENT_PATTERN.match(client):
                raise _Refused(400, f'{CLIENT_HEADER} is not a tab id', 'invalid_input')
            result = agent.registry.run_op(name, data, OpContext(source=SOURCE_PAGE,
                                                                 actor=client))
            self._send_json(200, _ok(result.model_dump(mode='json')))

        def _json_body(self) -> Optional[Dict[str, Any]]:
            length = self._drop_body(read=True)
            if not self.headers.get('Content-Type', '').lower().startswith('application/json'):
                raise _Refused(415, 'Send JSON: Content-Type application/json',
                               'unsupported_media_type')
            try:
                data = json.loads(length or b'{}')
            except ValueError:
                raise _Refused(400, 'The body is not JSON', 'invalid_input')
            if data is not None and not isinstance(data, dict):
                raise _Refused(400, 'The body must be a JSON object', 'invalid_input')
            return data

        def _drop_body(self, read: bool = False) -> bytes:
            """Take the request's body off the connection, so the next request on
            it starts in the right place."""
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY_BYTES:
                self.close_connection = True
                raise _Refused(413, 'The body is too large, or its length was not given',
                               'too_large')
            body = self.rfile.read(length) if length else b''
            return body if read else b''

        def _stream(self) -> None:
            """Events until the page goes away or the agent closes."""
            mailbox = agent.hub.open()
            self.close_connection = True
            try:
                self.send_response(200)
                self._cors()
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Cache-Control', 'no-cache')
                self.send_header('Connection', 'close')
                self.end_headers()
                while True:
                    waiting = mailbox.take(KEEP_ALIVE_SECONDS)
                    if waiting is None:
                        return
                    if not waiting:
                        self.wfile.write(b': keep-alive\n\n')
                    for kind, text in waiting.items():
                        self.wfile.write(f'event: {kind}\ndata: {text}\n\n'.encode())
                    self.wfile.flush()
            finally:
                agent.hub.leave(mailbox)

        # --- Sending ---

        def _cors(self) -> None:
            self.send_header('Access-Control-Allow-Origin', api.origin)
            self.send_header('Vary', 'Origin')

        def _send(self, status: int, body: bytes = b'', cors: bool = True,
                  content_type: Optional[str] = None) -> None:
            self.send_response(status)
            if cors:
                self._cors()
                if self.command == 'OPTIONS':
                    self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
                    self.send_header('Access-Control-Allow-Headers',
                                     f'Content-Type, {CLIENT_HEADER}')
                    self.send_header('Access-Control-Max-Age', '600')
                    if self.headers.get('Access-Control-Request-Private-Network'):
                        self.send_header('Access-Control-Allow-Private-Network', 'true')
            if content_type:
                self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def _send_json(self, status: int, payload: Dict[str, Any], cors: bool = True) -> None:
            self._send(status, json.dumps(payload).encode(), cors=cors,
                       content_type='application/json')

        def _send_error(self, refused: _Refused, cors: bool = True) -> None:
            self._send_json(refused.status, _error(refused.message, refused.code), cors=cors)

        def log_message(self, format, *args):
            log.debug('%s %s', self.address_string(), format % args)

    return Handler


# The same envelopes as the site's /api/ops (web/utils/responses.py)

def _ok(data: Any) -> Dict[str, Any]:
    return {'status': 'ok', 'data': data}


def _error(message: str, code: str, details: Any = None) -> Dict[str, Any]:
    payload = {'status': 'error', 'message': message, 'code': code}
    if details is not None:
        payload['details'] = details
    return payload
