"""API routes - one JSON endpoint for every op.

There are no per-feature API routes. The frontend calls
``POST /api/ops/<name>`` with the op's input as the JSON body; everything else
(validation, the op itself, output shape) is the op funnel in ``web/ops``.
"""
import io

from flask import Blueprint, request, send_file

from web.auth import login_required
from web.ops import SOURCE_WEB, FileOutput, OpError, OpKind, get_op, tool_definitions
from web.ops.web_adapter import run_web_op
from web.utils.responses import success_response, error_response

api_bp = Blueprint('api', __name__)


def op_response(result):
    """An op's output as a response: JSON, or a file to download."""
    if isinstance(result, FileOutput):
        return send_file(
            io.BytesIO(result.content),
            mimetype=result.mimetype,
            as_attachment=True,
            download_name=result.filename
        )
    return success_response(data=result.model_dump(mode='json'))


# Ops that change nothing may also be called with GET and a query string,
# so they work as plain links (e.g. the G-code download button).
_GET_KINDS = (OpKind.READ, OpKind.OUTPUT)


@api_bp.route('/ops')
@login_required
def list_ops():
    """List every op as a tool definition (name, description, schemas)."""
    return success_response(data={'ops': tool_definitions(SOURCE_WEB)})


@api_bp.route('/ops/<name>', methods=['GET', 'POST'])
@login_required
def call_op(name):
    """Run one op and return its output."""
    try:
        if request.method == 'GET':
            if get_op(name).kind not in _GET_KINDS:
                return error_response(f"Op '{name}' must be called with POST", 405)
            data = request.args.to_dict()
        else:
            data = request.get_json(silent=True)
        result = run_web_op(name, data)
    except OpError as e:
        return error_response(e.message, e.http_status, code=e.code, details=e.details)

    return op_response(result)
