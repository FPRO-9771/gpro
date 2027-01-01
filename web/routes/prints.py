"""Parts to be 3D printed - each one's page and its form posts. All data access goes through ops."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

prints_bp = Blueprint('prints', __name__)


@prints_bp.route('/printers')
@login_required
def printers():
    """What every 3D printer is doing. Filled in by static/js/printers.js."""
    return render_template('print/printers.html', printers=run_web_op('list_printer_status').printers)


@prints_bp.route('/check', methods=['POST'])
@login_required
def check():
    """Look in Onshape for changes to a project's parts, and say which may be out of date."""
    found = flash_op('check_printed_parts', form_data(['project_id']))
    if found:
        changed = [part for part in found.parts if part.shape == 'changed']
        unknown = [part for part in found.parts if part.shape == 'unknown']
        if changed:
            flash(f'{len(changed)} of {len(found.parts)} may be out of date: open each and press Get the latest.',
                  'warning')
        elif not unknown:
            flash('Nothing has changed in Onshape since these were downloaded', 'success')
        if unknown:
            flash(f"GPRO can't tell for {len(unknown)} until you get the latest of each once.", 'info')
        if found.missed:
            flash(f'Could not look in Onshape for: {", ".join(found.missed)}.', 'warning')
    return redirect(url_for('projects.view', project_id=request.form.get('project_id', type=int) or 0))


@prints_bp.route('/<id>')
@login_required
def view(id):
    """The part, how to print it, and its print file."""
    try:
        part = run_web_op('get_printed_part', {'id': id})
    except OpNotFound:
        abort(404)
    runs = run_web_op('list_print_runs', {'id': id}).runs
    running = [run for run in runs if run.state in ('waiting', 'sending', 'printing')]
    return render_template('print/view.html', part=part, running=running,
                           to_count=[run for run in runs if run.ask_good],
                           options=run_web_op('get_print_options'),
                           printers=run_web_op('list_printers').printers)


@prints_bp.route('/<id>/good', methods=['POST'])
@login_required
def good(id):
    """Say how many of a print that is done came out well."""
    flash_op('count_good_prints', form_data(['print_id', 'good']), 'Counted. Put the good ones in the bin.')
    return redirect(url_for('prints.view', id=id))


@prints_bp.route('/add', methods=['POST'])
@login_required
def add():
    """Get the model from Onshape and open the part."""
    part = flash_op('add_printed_part', form_data(['onshape_id', 'name', 'project_id', 'category']))
    if not part:
        return redirect(url_for('onshape.part', id=request.form.get('onshape_id', '')))
    return redirect(url_for('prints.view', id=part.id))


@prints_bp.route('/tab')
@login_required
def tab():
    """Choose parts of one Onshape tab to get together."""
    try:
        document = run_web_op('get_onshape_document', {'id': request.args.get('document', '')})
    except OpNotFound:
        abort(404)
    parts = [part for part in document.parts if part.element_id == request.args.get('id')]
    if not parts:
        abort(404)
    return render_template(
        'print/tab.html', document=document, parts=parts,
        here={found.onshape_id: found.part for found in run_web_op(
            'list_prints_of_onshape_tab',
            {'document_id': document.id, 'element_id': parts[0].element_id}).prints},
        projects=run_web_op('list_projects').projects,
        place=run_web_op('suggest_onshape_place', {'onshape_id': parts[0].id}),
        categories=run_web_op('list_categories').categories)


@prints_bp.route('/tab', methods=['POST'])
@login_required
def add_tab():
    """Get the chosen parts, and show them in their project."""
    chosen = [{'onshape_id': id, 'name': request.form.get(f'name-{id}', '')}
              for id in request.form.getlist('part')]
    made = flash_op('add_printed_parts', {'parts': chosen, **form_data(['project_id', 'category'])})
    if not made:
        return redirect(url_for('prints.tab', id=request.form.get('tab', ''),
                                document=request.form.get('document', '')))
    count = len(made.parts)
    flash(f'Got {count} part{"s" if count != 1 else ""} from Onshape', 'success')
    if made.missing:
        flash(f'Onshape did not send: {", ".join(made.missing)}. If a part was renamed there, a '
              'mentor can press Refresh This Document, then try again.', 'warning')
    return redirect(url_for('projects.view', project_id=made.parts[0].project.id))


@prints_bp.route('/<id>/refresh', methods=['POST'])
@login_required
def refresh(id):
    """Get the model again."""
    flash_op('refresh_printed_part', {'id': id}, 'Got the latest model from Onshape')
    return redirect(url_for('prints.view', id=id))


@prints_bp.route('/<id>/delete', methods=['POST'])
@login_required
def delete(id):
    """Remove the part from GPRO, and go to the project it was in."""
    try:
        project = run_web_op('get_printed_part', {'id': id}).project
    except OpNotFound:
        abort(404)
    if flash_op('delete_printed_part', {'id': id}, 'Part removed') is None:
        return redirect(url_for('prints.view', id=id))
    return redirect(url_for('projects.view', project_id=project.id))
