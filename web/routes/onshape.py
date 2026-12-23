"""The Onshape library pages. ROUGH TEST (plans/onshape-import.md)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops import OpError
from web.ops.web_adapter import flash_op, form_data, run_web_op

onshape_bp = Blueprint('onshape', __name__)


@onshape_bp.route('/')
@login_required
def library():
    """A folder, or what a search found."""
    data = {'query': request.args.get('q', ''), 'everywhere': 'everywhere' in request.args}
    if request.args.get('folder'):
        data['folder_id'] = request.args['folder']
    try:
        listing = run_web_op('browse_onshape', data)
    except OpError as error:
        flash(error.message, 'error')
        return redirect(url_for('onshape.library'))
    return render_template('onshape/library.html', listing=listing, **data)


@onshape_bp.route('/document')
@login_required
def document():
    """The parts of a document. The page loads them if they aren't here yet."""
    try:
        found = run_web_op('get_onshape_document', {'id': request.args.get('id', '')})
    except OpError as error:
        flash(error.message, 'error')
        return redirect(url_for('onshape.library'))
    return render_template('onshape/document.html', document=found)


@onshape_bp.route('/part')
@login_required
def part():
    """What GPRO makes of a part, before creating it."""
    data = {'id': request.args.get('id', '')}
    if request.args.get('material_id'):
        data['material_id'] = request.args['material_id']
    try:
        plan = run_web_op('read_onshape_part', data)
    except OpError as error:
        flash(error.message, 'error')
        return redirect(url_for('onshape.library'))
    return render_template('onshape/part.html', plan=plan,
                           categories=run_web_op('list_categories').categories)


@onshape_bp.route('/import', methods=['POST'])
@login_required
def import_part():
    """Create the GPRO part and open it."""
    created = flash_op('import_onshape_part',
                       form_data(['id', 'name', 'category', 'material_id']),
                       'Part created from Onshape. Check every job before cutting.')
    if not created:
        return redirect(url_for('onshape.part', id=request.form.get('id', '')))
    return redirect(url_for('parts.view', part_id=created.id))
