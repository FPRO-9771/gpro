"""GPRO as a small OAuth 2.1 server, for Claude (or ChatGPT) connecting to /mcp.

Claude registers itself, sends the person here to sign in and say yes, and gets
a token it sends with every /mcp call. Who the person is comes from the site's
sign-in (web/auth.py), so anyone who can use the site can connect.

Nothing is stored: client ids, codes and tokens are values signed with
SECRET_KEY, each kind under its own salt so one can't pass for another.
The tokens carry who the person is, and a pass that fpro.team gave for them.
Claude has to renew them every hour, and then fpro.team is asked who they are
now: so someone who is switched off there is out within the hour.

The same design as ScoutPro's (its web/services/oauth_service.py). Like
web/auth.py, this is signing in, which is not an op.
"""
import base64
import hashlib
import hmac
import time
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlsplit

from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from web.auth import User, user_from
from web.fpro_sign_in import person_with

SCOPE = 'gpro'
CODE_SECONDS = 60
REQUEST_SECONDS = 600                   # how long the "Allow" page stays good
ACCESS_SECONDS = 3600
REFRESH_SECONDS = 60 * 60 * 24 * 30

# Where a signed-in person may be sent back to: Claude's or ChatGPT's apps, or a program
# on their own machine (Claude Code). Anywhere else could be a page collecting tokens.
REDIRECT_HOSTS = {'claude.ai', 'claude.com', 'chatgpt.com'}
LOOPBACK_HOSTS = {'localhost', '127.0.0.1', '::1'}

# What of Claude's request to sign someone in is carried through the "Allow" page
REQUEST_FIELDS = ('client_id', 'redirect_uri', 'code_challenge', 'state')

_used_codes: Dict[str, float] = {}      # code -> when it stops mattering (one server process)


class OAuthError(Exception):
    """A refusal, in the words OAuth gives it (`invalid_grant`, ...)."""

    def __init__(self, error: str, description: str = ''):
        super().__init__(description or error)
        self.error = error
        self.description = description


def _signer(salt: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt=f'oauth-{salt}')


def _sign(salt: str, data: dict) -> str:
    return _signer(salt).dumps(data)


def _read(salt: str, value: Optional[str], max_age: Optional[int] = None) -> Optional[dict]:
    """The data in a signed value, or None if it is forged, damaged or too old."""
    try:
        return _signer(salt).loads(value or '', max_age=max_age)
    except BadData:
        return None


class OAuthService:

    # --- Clients (Claude registering itself) ---

    @staticmethod
    def allowed_redirect(uri: Optional[str]) -> bool:
        parts = urlsplit(uri or '')
        if parts.scheme == 'https':
            return parts.hostname in REDIRECT_HOSTS
        return parts.scheme == 'http' and parts.hostname in LOOPBACK_HOSTS

    @staticmethod
    def register_client(redirect_uris: Optional[List[str]], name: Optional[str] = None) -> str:
        if not redirect_uris or not isinstance(redirect_uris, list) \
                or not all(isinstance(u, str) and OAuthService.allowed_redirect(u) for u in redirect_uris):
            raise OAuthError('invalid_redirect_uri',
                             'redirect_uris must be on claude.ai, claude.com, chatgpt.com or this computer')
        return _sign('client', {'redirect_uris': redirect_uris, 'name': str(name or '')[:80]})

    @staticmethod
    def check_client(client_id: Optional[str], redirect_uri: Optional[str]) -> dict:
        """The client's registration if `redirect_uri` is one of its own."""
        client = _read('client', client_id)
        if not client or not _same_redirect(redirect_uri, client['redirect_uris']):
            raise OAuthError('invalid_request', 'Unknown client or redirect address')
        return client

    # --- The "Allow" page ---

    @staticmethod
    def hold_request(request_args) -> str:
        """Claude's request, signed, to ride in the "Allow" page's form."""
        return _sign('request', {k: request_args.get(k, '') for k in REQUEST_FIELDS})

    @staticmethod
    def read_request(held: Optional[str]) -> Optional[dict]:
        return _read('request', held, max_age=REQUEST_SECONDS)

    # --- Codes and tokens ---

    @staticmethod
    def issue_code(person: dict, ticket: str, held_request: dict) -> str:
        return _sign('code', {'person': person, 'pass': ticket, **{k: held_request[k] for k in
                                                 ('client_id', 'redirect_uri', 'code_challenge')}})

    @staticmethod
    def redeem_code(code: Optional[str], client_id: Optional[str],
                    redirect_uri: Optional[str], verifier: Optional[str]) -> dict:
        """Tokens for a code Claude was just handed. A code works once."""
        grant = _read('code', code, max_age=CODE_SECONDS)
        if not grant or code in _used_codes:
            raise OAuthError('invalid_grant', 'Code is wrong, used or expired')
        if grant['client_id'] != client_id or grant['redirect_uri'] != redirect_uri:
            raise OAuthError('invalid_grant', 'Code was issued to another client')
        if not _pkce_matches(verifier, grant['code_challenge']):
            raise OAuthError('invalid_grant', 'code_verifier does not match')
        _remember_used(code)
        return OAuthService._tokens(grant['person'], grant['pass'], client_id)

    @staticmethod
    def refresh(refresh_token: Optional[str], client_id: Optional[str]) -> dict:
        grant = _read('refresh', refresh_token, max_age=REFRESH_SECONDS)
        if not grant or grant['client_id'] != client_id or 'pass' not in grant:
            raise OAuthError('invalid_grant', 'Refresh token is wrong or expired')
        try:
            now = person_with(grant['pass'])
        except (OSError, ValueError):       # no answer is not a no: ask again in an hour
            now = grant['person'], grant['pass']
        if not now or not user_from(now[0]):
            raise OAuthError('invalid_grant', 'This person may not use GPRO any more')
        return OAuthService._tokens(*now, client_id)

    @staticmethod
    def _tokens(person: dict, ticket: str, client_id: str) -> dict:
        return {
            # The pass is for asking fpro.team for the person's documents
            'access_token': _sign('access', {'person': person, 'pass': ticket}),
            'token_type': 'Bearer',
            'expires_in': ACCESS_SECONDS,
            'refresh_token': _sign('refresh', {'person': person, 'pass': ticket, 'client_id': client_id}),
            'scope': SCOPE,
        }

    @staticmethod
    def user_for_token(access_token: Optional[str]) -> Optional[User]:
        """The user a /mcp call is made as, or None. Good for an hour."""
        return OAuthService.caller(access_token)[0]

    @staticmethod
    def caller(access_token: Optional[str]) -> Tuple[Optional[User], Optional[str]]:
        """The user a /mcp call is made as, and their pass. Both are None if they may not. A token
        from before it carried the pass has only a user, until it is renewed within the hour."""
        grant = _read('access', access_token, max_age=ACCESS_SECONDS)
        user = user_from(grant.get('person')) if grant else None
        return (user, grant.get('pass')) if user else (None, None)


def _same_redirect(uri: Optional[str], registered: List[str]) -> bool:
    """Exact match, except that a program on this computer may pick its port."""
    if uri in registered:
        return True
    parts = urlsplit(uri or '')
    if parts.scheme != 'http' or parts.hostname not in LOOPBACK_HOSTS:
        return False
    return any((r.scheme, r.hostname, r.path) == (parts.scheme, parts.hostname, parts.path)
               for r in map(urlsplit, registered))


def _pkce_matches(verifier: Optional[str], challenge: Optional[str]) -> bool:
    if not verifier or not challenge:
        return False
    digest = hashlib.sha256(verifier.encode('ascii', 'ignore')).digest()
    return hmac.compare_digest(base64.urlsafe_b64encode(digest).rstrip(b'=').decode(), challenge)


def _remember_used(code: str) -> None:
    now = time.time()
    for old in [c for c, until in _used_codes.items() if until < now]:
        del _used_codes[old]
    _used_codes[code] = now + CODE_SECONDS
