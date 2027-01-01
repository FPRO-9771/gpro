"""Parts to be 3D printed - each one's page and its form posts. All data access goes through ops."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from werkzeug.exceptions import RequestEntityTooLarge

from web.auth import login_required
from web.mcp.render import render_upload
from web.ops import OpError, OpNotFound
from web.ops.printing import MOST_FILE_BYTES
from web.ops.web_adapter import flash_op, form_data, run_web_op, upload_model

prints_bp = Blueprint('prints', __name__)

MOST_MB = MOST_FILE_BYTES // 1024 ** 2
TOO_BIG = f'That file is too big. The most is {MOST_MB} MB.'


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
                           most_mb=MOST_MB,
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


# --- From a file ---

def _model_file():
    """The file a form sent, as the ops take it. None, having said why, if there isn't one."""
    request.max_content_length = MOST_FILE_BYTES + 100_000     # and the rest of the form
    try:
        file = request.files.get('file')
    except RequestEntityTooLarge:
        flash(TOO_BIG, 'error')
        return None
    if not file or not file.filename:
        flash('Choose a file first', 'error')
        return None
    return {'file': file.read(), 'file_name': file.filename[-200:], **form_data(['units'])}


def _say_if_not_kept(part):
    if part and part.not_kept:
        flash(part.not_kept, 'warning')


@prints_bp.route('/new')
@login_required
def new():
    """Choose a file to print. An address can say what to start the form with."""
    return render_template(
        'print/new.html', most_mb=MOST_MB, projects=run_web_op('list_projects').projects,
        categories=run_web_op('list_categories').categories,
        place={'name': request.args.get('name'), 'category': request.args.get('category'),
               'project_id': request.args.get('project_id', type=int)})


@prints_bp.route('/new', methods=['POST'])
@login_required
def add_file():
    """Make a part from the file, and open it."""
    file = _model_file()
    if not file:
        return redirect(url_for('prints.new'))
    place = form_data(['name', 'project_id', 'category'])
    part = flash_op('add_printed_file', {**file, **place})
    _say_if_not_kept(part)
    return redirect(url_for('prints.view', id=part.id) if part else url_for('prints.new', **place))


@prints_bp.route('/<id>/file', methods=['POST'])
@login_required
def replace_file(id):
    """Give the part a corrected file."""
    file = _model_file()
    if file:
        _say_if_not_kept(flash_op('replace_printed_file', {'id': id, **file}, 'File replaced. Check the size.'))
    return redirect(url_for('prints.view', id=id))


@prints_bp.route('/upload/<token>', methods=['PUT', 'POST'])
def upload(token):
    """Where Claude sends a file, from start_model_upload. The address is the permission, so nobody
    has to be signed in. Answers in words, for Claude to read."""
    request.max_content_length = MOST_FILE_BYTES
    try:
        part = upload_model(token, request.get_data)
    except RequestEntityTooLarge:
        return TOO_BIG + '\n', 413, {'Content-Type': 'text/plain; charset=utf-8'}
    except OpError as e:
        return e.message + '\n', e.http_status, {'Content-Type': 'text/plain; charset=utf-8'}
    return (render_upload(part, url_for('prints.view', id=part.id, _external=True)) + '\n', 200,
            {'Content-Type': 'text/plain; charset=utf-8'})


# --- Several from Onshape ---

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
