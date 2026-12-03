"""API response helper functions."""
from flask import jsonify


def success_response(data=None, message=None):
    """Return a successful API response."""
    response = {"status": "ok"}
    if data is not None:
        response["data"] = data
    if message is not None:
        response["message"] = message
    return jsonify(response), 200


def error_response(message, status_code=400, code=None, details=None):
    """Return an error API response."""
    response = {"status": "error", "message": message}
    if code is not None:
        response["code"] = code
    if details is not None:
        response["details"] = details
    return jsonify(response), status_code
