"""Flask adapter for ops: how page routes and the HTTP API call ``run_op``.

The web UI is one caller of the op funnel (MCP will be another). Nothing here
contains business logic.
"""
from typing import Any, Callable, Dict, Iterable, Optional

from flask import flash, request

from web.auth import current_user
from web.ops.core import SOURCE_WEB, OpContext, OpDenied, OpError, OpOutput, run_op
from web.services.errors import ServiceError
from web.services.model_upload import ModelUpload
from web.services.print_helper_service import PrintHelperService


def run_web_op(name: str, data: Optional[Dict[str, Any]] = None) -> OpOutput:
    """Run an op on behalf of the web UI. Raises OpError on failure."""
    user = current_user()
    ctx = OpContext(
        source=SOURCE_WEB,
        actor=user.name if user else None,
        person=user.name if user else None,
        user_id=user.id if user else None,
        mentor=bool(user and user.is_mentor),
    )
    return run_op(name, data, ctx)


def flash_op(name: str, data: Optional[Dict[str, Any]],
             success: Optional[str] = None) -> Optional[OpOutput]:
    """Run an op from a form post and flash the outcome.

    Returns the op's output, or None if it failed (the error is flashed).
    """
    try:
        result = run_web_op(name, data)
    except OpError as e:
        flash(e.message, 'error')
        return None
    if success:
        flash(success, 'success')
    return result


def form_data(fields: Iterable[str] = (), checkboxes: Iterable[str] = (),
              blank_as_none: bool = False) -> Dict[str, Any]:
    """Collect op input from the submitted HTML form.

    Args:
        fields: Text/number/select inputs to read. Missing ones are skipped.
        checkboxes: Checkbox inputs; always included, as True or False.
        blank_as_none: Send blank inputs as None (clears the value) instead of
            skipping them (leaves the value unchanged).
    """
    data: Dict[str, Any] = {}
    for field in fields:
        value = request.form.get(field)
        if value is None:
            continue
        if value.strip() == '':
            if blank_as_none:
                data[field] = None
            continue
        data[field] = value
    for checkbox in checkboxes:
        data[checkbox] = request.form.get(checkbox) == 'on'
    return data


def upload_model(token: str, read: Callable[[], bytes]) -> OpOutput:
    """Make or change a part to print with a file sent to an address from ``start_model_upload``.
    The address is the permission: it was given to ``actor``, for this one part.

    Args:
        read: Gets the file. Only called if the address is good
    """
    try:
        said = ModelUpload.read(token)
    except ServiceError as e:
        raise OpDenied(e.message) from e
    ctx = OpContext(source=SOURCE_WEB, actor=said.pop('actor'))
    name = 'add_printed_file' if said.pop('new') else 'replace_printed_file'
    return run_op(name, {**said, 'file': read()}, ctx)


def helper_from_key(key: str) -> Optional[str]:
    """The id of the print helper with this key, or None."""
    helper = PrintHelperService.by_key(key)
    return helper.id if helper else None


def helper_script(name: str, url: str) -> str:
    """The script that installs or removes the print helper on a Mac."""
    return PrintHelperService.script(name, url)
