"""OAuth endpoints Claude uses to sign someone in to /mcp (web/mcp/oauth.py).

    /mcp answers 401  ->  Claude reads the two /.well-known documents
    -> registers at /oauth/register -> opens /oauth/authorize in the person's browser
    -> signing in at fpro.team, if they aren't signed in -> they press Allow
    -> back to Claude with a code -> Claude swaps the code for tokens at /oauth/token
"""
from urllib.parse import urlencode

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, url_for

from web.auth import ask_who, current_user
from web.fpro_sign_in import current_person, lasting_pass
from web.mcp.oauth import SCOPE, OAuthError, OAuthService

oauth_bp = Blueprint('oauth', __name__)


def public_url(path: str = '') -> str:
    """This site's address as the outside world sees it."""
    return request.url_root.rstrip('/') + path


def resource_metadata_url() -> str:
    return public_url('/.well-known/oauth-protected-resource')


# --- Discovery ---

@oauth_bp.route('/.well-known/oauth-protected-resource')
@oauth_bp.route('/.well-known/oauth-protected-resource/mcp')
def protected_resource():
    return jsonify(
        resource=public_url('/mcp'),
        authorization_servers=[public_url()],
        scopes_supported=[SCOPE],
        bearer_methods_supported=['header'],
    )


@oauth_bp.route('/.well-known/oauth-authorization-server')
@oauth_bp.route('/.well-known/oauth-authorization-server/mcp')
def authorization_server():
    return jsonify(
        issuer=public_url(),
        authorization_endpoint=public_url('/oauth/authorize'),
        token_endpoint=public_url('/oauth/token'),
        registration_endpoint=public_url('/oauth/register'),
        response_types_supported=['code'],
        grant_types_supported=['authorization_code', 'refresh_token'],
        code_challenge_methods_supported=['S256'],
        token_endpoint_auth_methods_supported=['none'],
        # offline_access: every sign-in gets a refresh token, and clients look for the name
        scopes_supported=[SCOPE, 'offline_access'],
        # Codes go back with `iss` (RFC 9207), which lets ChatGPT use one fixed redirect address
        authorization_response_iss_parameter_supported=True,
    )


# --- Registration ---

@oauth_bp.route('/oauth/register', methods=['POST'])
def register():
    body = request.get_json(silent=True) or {}
    try:
        client_id = OAuthService.register_client(body.get('redirect_uris'), body.get('client_name'))
    except OAuthError as e:
        return _refused(e)
    return jsonify(
        client_id=client_id,
        client_name=body.get('client_name'),
        redirect_uris=body['redirect_uris'],
        grant_types=['authorization_code', 'refresh_token'],
        response_types=['code'],
        token_endpoint_auth_method='none',
    ), 201


# --- Sign-in ---

@oauth_bp.route('/oauth/authorize')
def authorize():
    """Ask the signed-in person whether this AI app may use GPRO as them."""
    args = request.args
    try:
        client = OAuthService.check_client(args.get('client_id'), args.get('redirect_uri'))
    except OAuthError as e:
        return _no_access(e.description, 400)
    if args.get('response_type') != 'code' or not args.get('code_challenge') \
            or args.get('code_challenge_method') != 'S256':
        return _back_to_client(args['redirect_uri'], args.get('state'), error='invalid_request')
    if current_user() is None:
        return ask_who()        # they come back here once they have signed in
    return render_template('oauth/authorize.html', client_name=client['name'],
                           held_request=OAuthService.hold_request(args))


@oauth_bp.route('/oauth/authorize', methods=['POST'])
def decide():
    """The answer from the "Allow" page. The session cookie is not sent with a
    form posted from another site, so only that page can say yes."""
    held = OAuthService.read_request(request.form.get('request'))
    if not held or current_user() is None:
        return _no_access('That took too long. Go back to your AI app and connect again.', 400)
    if request.form.get('decision') != 'allow':
        return _back_to_client(held['redirect_uri'], held['state'], error='access_denied')
    try:
        ticket = lasting_pass()
    except (OSError, ValueError):
        current_app.logger.exception('fpro.team gave no pass')
        return _no_access('fpro.team did not answer. Go back to your AI app and connect again.', 503)
    return _back_to_client(held['redirect_uri'], held['state'],
                           code=OAuthService.issue_code(current_person(), ticket, held))


# --- Tokens ---

@oauth_bp.route('/oauth/token', methods=['POST'])
def token():
    form = request.form
    try:
        if form.get('grant_type') == 'authorization_code':
            tokens = OAuthService.redeem_code(form.get('code'), form.get('client_id'),
                                              form.get('redirect_uri'), form.get('code_verifier'))
        elif form.get('grant_type') == 'refresh_token':
            tokens = OAuthService.refresh(form.get('refresh_token'), form.get('client_id'))
        else:
            raise OAuthError('unsupported_grant_type')
    except OAuthError as e:
        return _refused(e)
    response = jsonify(tokens)
    response.headers['Cache-Control'] = 'no-store'
    return response


# --- Helpers ---

def _back_to_client(redirect_uri, state, **params):
    if state:
        params['state'] = state
    params['iss'] = public_url()
    return redirect(redirect_uri + ('&' if '?' in redirect_uri else '?') + urlencode(params))


def _refused(e: OAuthError):
    return jsonify(error=e.error, error_description=e.description), 400


def _no_access(message: str, status: int):
    return render_template('oauth/no_access.html', message=message), status
