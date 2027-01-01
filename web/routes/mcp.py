"""/mcp: where Claude talks to GPRO (web/mcp). Every call carries a token from
/oauth/token; without one the answer says where to sign in."""
from flask import Blueprint, jsonify, request

from web.mcp import protocol
from web.routes.oauth import resource_metadata_url
from web.mcp.oauth import OAuthService

mcp_bp = Blueprint('mcp', __name__)


@mcp_bp.route('/mcp', methods=['POST'])
def call():
    scheme, _, token = request.headers.get('Authorization', '').partition(' ')
    user, ticket = OAuthService.caller(token.strip()) if scheme.lower() == 'bearer' else (None, None)
    if not user:
        response = jsonify(error='invalid_token')
        response.headers['WWW-Authenticate'] = f'Bearer resource_metadata="{resource_metadata_url()}"'
        return response, 401

    message = request.get_json(silent=True)
    if not isinstance(message, dict):
        return jsonify(protocol.error(None, protocol.INVALID_REQUEST, 'Expected one JSON-RPC message')), 400
    reply = protocol.handle(message, user, ticket)
    return ('', 202) if reply is None else jsonify(reply)
