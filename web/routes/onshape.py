"""The In Onshape tab of the parts page, and importing a part. ROUGH TEST (plans/onshape-import.md)."""
from flask import Blueprint, flash, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops import OpError
from web.ops.web_adapter import flash_op, form_data, run_web_op
from web.routes.parts_page import onshape_tabs, page_frame

onshape_bp = Blueprint('onshape', __name__)


@onshape_bp.route('/')
@login_required
def library():
    """The parts page's In Onshape tab: a folder. Each ``open`` is a document to show opened."""
    folder_id = request.args.get('folder')
    try:
        listing = run_web_op('browse_onshape', {'folder_id': folder_id} if folder_id else {})
    except OpError as error:
        flash(error.message, 'error')
        return redirect(url_for('onshape.library'))
    here = {document.id for document in listing.documents}
    opened = {id: _contents(id) for id in request.args.getlist('open') if id in here}
    return render_template('onshape/library.html', **page_frame(), listing=listing, opened=opened,
                           allowance=run_web_op('get_onshape_allowance'))


def _contents(document_id):
    """What onshape/_document.html needs."""
    document = run_web_op('get_onshape_document', {'id': document_id})
    listed = {part.id for found in document.parts for part in found.gpro_parts}
    return {'document': document, 'tabs': onshape_tabs(document.parts),
            # GPRO parts linked to something here that isn't among the parts copied
            'unlisted': [part for part in document.gpro_parts if part.id not in listed]}


@onshape_bp.route('/document')
@login_required
def document():
    """To a document, opened in its folder; with ``fragment``, only what is in it."""
    document_id = request.args.get('id', '')
    try:
        if 'fragment' in request.args:
            return render_template('onshape/_document.html', **_contents(document_id))
        trail = run_web_op('get_onshape_document', {'id': document_id}).trail
    except OpError as error:
        if 'fragment' in request.args:
            return error.message, 404
        flash(error.message, 'error')
        return redirect(url_for('onshape.library'))
    return redirect(url_for('onshape.library', folder=trail[-1].id if trail else None,
                            open=document_id, _anchor=f'document-{document_id}'))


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
                           prints=run_web_op('list_prints_of_onshape_part',
                                             {'onshape_id': plan.part.id}).parts,
                           projects=run_web_op('list_projects').projects,
                           place=run_web_op('suggest_onshape_place', {'onshape_id': plan.part.id}),
                           categories=run_web_op('list_categories').categories)


@onshape_bp.route('/import', methods=['POST'])
@login_required
def import_part():
    """Create the GPRO part and open it."""
    created = flash_op('import_onshape_part',
                       form_data(['id', 'name', 'project_id', 'category', 'material_id'],
                                 checkboxes=['cut_to_length']),
                       'Part created from Onshape. Check every job before cutting.')
    if not created:
        return redirect(url_for('onshape.part', id=request.form.get('id', '')))
    return redirect(url_for('parts.view', part_id=created.id))
