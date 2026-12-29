"""The print helper's way in: the program on a lab computer that talks to the 3D printers.

It signs in with a key of its own, and can run only the ops in HELPER_OPS.
"""
import hmac

from flask import Blueprint, current_app, request

from web.ops import SOURCE_HELPER, OpContext, OpError, run_op
from web.routes.api import op_response
from web.utils.responses import error_response

helper_bp = Blueprint('helper', __name__)


@helper_bp.route('/ops/<name>', methods=['POST'])
def call_op(name):
    """Run one of the helper's ops."""
    key = current_app.config.get('PRINT_HELPER_KEY') or ''
    given = request.headers.get('Authorization', '').removeprefix('Bearer ')
    if not key or not hmac.compare_digest(given.encode(), key.encode()):
        return error_response('That is not the print helper key', 401, code='denied')
    try:
        return op_response(run_op(name, request.get_json(silent=True), OpContext(source=SOURCE_HELPER)))
    except OpError as e:
        return error_response(e.message, e.http_status, code=e.code, details=e.details)
