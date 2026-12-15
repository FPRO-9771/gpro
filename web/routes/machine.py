"""The CNC page: the machine, as every computer sees it.

    GET /cnc/         what the machine is doing, read-only, from the agent's reports
    GET /cnc/setup    how to set up the shop laptop, and where its browser is marked

The page is drawn by its script from the ``get_machine_status`` and
``list_machine_runs`` ops. Nothing here, and nothing on the site's server, can
send the machine a command. With machine control switched off there is no page.
"""
from flask import Blueprint, abort, current_app, render_template, request

from web.auth import login_required
from web.ops.web_adapter import run_web_op

machine_bp = Blueprint('machine', __name__)


@machine_bp.route('/')
@login_required
def cnc():
    """The CNC page, in its read-only form."""
    if run_web_op('get_machine_status').control == 'off':
        abort(404)
    return render_template('machine/cnc.html')


@machine_bp.route('/setup')
@login_required
def setup():
    """Set up the shop laptop. Reachable whatever machine control is switched to,
    so the laptop can be made ready before anything is shown."""
    site = request.url_root.rstrip('/')
    return render_template(
        'machine/setup.html',
        install_line=f'curl -fsSL {site}/agent/install.sh | sh',
        uninstall_line=f'curl -fsSL {site}/agent/uninstall.sh | sh',
        # The key only lets its holder post the machine's status and cut history,
        # so anyone signed in may see it
        machine_key=current_app.config.get('MACHINE_KEY'),
    )
