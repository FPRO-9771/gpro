"""Parts to be 3D printed - each one's page and its form posts. All data access goes through ops."""
from flask import Blueprint, abort, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

prints_bp = Blueprint('prints', __name__)


@prints_bp.route('/<id>')
@login_required
def view(id):
    """The part, how to print it, and its print file."""
    try:
        part = run_web_op('get_printed_part', {'id': id})
    except OpNotFound:
        abort(404)
    return render_template('print/view.html', part=part, options=run_web_op('get_print_options'),
                           printers=run_web_op('list_printers').printers)


@prints_bp.route('/add', methods=['POST'])
@login_required
def add():
    """Get the model from Onshape and open the part."""
    part = flash_op('add_printed_part', form_data(['onshape_id', 'name', 'category']))
    if not part:
        return redirect(url_for('onshape.part', id=request.form.get('onshape_id', '')))
    return redirect(url_for('prints.view', id=part.id))


@prints_bp.route('/<id>/refresh', methods=['POST'])
@login_required
def refresh(id):
    """Get the model again."""
    flash_op('refresh_printed_part', {'id': id}, 'Got the latest model from Onshape')
    return redirect(url_for('prints.view', id=id))


@prints_bp.route('/<id>/delete', methods=['POST'])
@login_required
def delete(id):
    """Remove the part from GPRO."""
    if flash_op('delete_printed_part', {'id': id}, 'Part removed') is None:
        return redirect(url_for('prints.view', id=id))
    return redirect(url_for('main.index'))
