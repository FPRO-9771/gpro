"""The print helper's way in: the program on each lab computer that talks to the 3D printers.

Each computer signs in with a key of its own, and can run only the ops in HELPER_OPS. The two
scripts are open to anyone: they hold no secrets, and setting up a computer needs a mentor's code.
"""
from flask import Blueprint, Response, abort, request

from web.ops import SOURCE_HELPER, OpContext, OpError, run_op
from web.ops.web_adapter import helper_from_key, helper_script
from web.routes.api import op_response
from web.utils.responses import error_response

helper_bp = Blueprint('helper', __name__)


@helper_bp.route('/<any(install, remove):name>')
def script(name):
    """What a mentor pastes into a Mac runs this."""
    url = request.url_root.rstrip('/')
    if not url.startswith('https://') and request.host.split(':')[0] not in ('localhost', '127.0.0.1'):
        abort(400)      # its key would go over the network for anyone to read
    return Response(helper_script(name, url), mimetype='text/plain')


@helper_bp.route('/ops/<name>', methods=['POST'])
def call_op(name):
    """Run one of the helper's ops."""
    helper = helper_from_key(request.headers.get('Authorization', '').removeprefix('Bearer '))
    if not helper and name != 'enroll_print_helper':    # that one checks a mentor's code
        return error_response('This computer has to be set up again', 401, code='denied')
    try:
        return op_response(run_op(name, request.get_json(silent=True),
                                  OpContext(source=SOURCE_HELPER, actor=helper)))
    except OpError as e:
        return error_response(e.message, e.http_status, code=e.code, details=e.details)
