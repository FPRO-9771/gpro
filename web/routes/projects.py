"""Projects on the parts page: opening one, its form posts, and moving parts between them. All data
access goes through ops."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from web.auth import current_user, login_required
from web.ops.web_adapter import flash_op, form_data, run_web_op
from web.routes.parts_page import by_category, onshape_urls, page_frame

projects_bp = Blueprint('projects', __name__)


def _project_page(project_id):
    return redirect(url_for('projects.view', project_id=project_id))


@projects_bp.route('/<int:project_id>')
@login_required
def view(project_id):
    """The parts page, inside a project: what it is, and a folder for each category, or its build
    list once its parts are counted."""
    frame = page_frame(project_id)
    if not frame['project']:
        abort(404)
    inside = [[part for part in parts if part.project.id == project_id]
              for parts in (frame['parts'], frame['prints'])]
    about, urls = run_web_op('get_project', {'project_id': project_id}), onshape_urls()
    return render_template('project.html', **frame, folders=by_category(*inside), about=about,
                           project_prints=inside[1], onshape_urls=urls,
                           build_list=_build_list(frame, *inside, urls) if about.counting_since else None)


def _build_list(frame, parts, prints, urls):
    """What static/js/build-list.js starts with. ``parts`` is what a part's row has that the build
    list doesn't: its page, where it is in Onshape, and whether it is out of date."""
    materials = {material.id: material.display_name for material in frame['materials']}
    rows = {part.id: {
        'page': url_for('parts.view', part_id=part.id), 'onshape': urls.get(part.id),
        'material': materials.get(part.material_id, 'No material'),
        'download': url_for('api.call_op', name='download_part', part_id=part.id) if part.job_count else None,
        'warning': ('Out of date', 'Changed in GPRO since it was sent to Onshape')
        if part.id in urls and part.onshape in ('changed', 'unknown') else None,
    } for part in parts}
    rows.update({part.id: {
        'page': url_for('prints.view', id=part.id), 'onshape': part.url,
        'warning': ('May be out of date', 'Its tab has been edited in Onshape since this was downloaded')
        if part.shape == 'changed' else None,
    } for part in prints})
    project_id = frame['project'].id
    return {
        'projectId': project_id, 'me': current_user().name, 'parts': rows,
        'list': run_web_op('get_build_list', {'project_id': project_id}).model_dump(mode='json'),
        'stores': run_web_op('list_stores').model_dump()['stores'],
        'categories': [category.name for category in frame['all_categories']]}


@projects_bp.route('/create', methods=['POST'])
@login_required
def create():
    """Add a project and open it."""
    project = flash_op('create_project', form_data(['name', 'season_id']))
    if not project:
        return redirect(url_for('main.index', season=request.form.get('season_id')))
    return _project_page(project.id)


@projects_bp.route('/<int:project_id>/update', methods=['POST'])
@login_required
def update(project_id):
    """Rename a project, or move it to another season."""
    flash_op('update_project', {'project_id': project_id, **form_data(['name', 'season_id'])},
             'Project saved')
    return _project_page(project_id)


@projects_bp.route('/<int:project_id>/about', methods=['POST'])
@login_required
def about(project_id):
    """Save a project's description and links. A link with no address is left out."""
    links = zip(*(request.form.getlist(f'link_{part}') for part in ('url', 'name', 'note')))
    flash_op('update_project', {
        'project_id': project_id, 'description': request.form.get('description', ''),
        'links': [{'url': url, 'name': name, 'note': note} for url, name, note in links if url.strip()]},
        'Project saved')
    return _project_page(project_id)


@projects_bp.route('/<int:project_id>/counting', methods=['POST'])
@login_required
def counting(project_id):
    """Start counting a project's parts, or stop."""
    flash_op('update_project', {'project_id': project_id, 'counting': 'counting' in request.form})
    return _project_page(project_id)


@projects_bp.route('/<int:project_id>/delete', methods=['POST'])
@login_required
def delete(project_id):
    """Delete an empty project."""
    if flash_op('delete_project', {'project_id': project_id}, 'Project deleted') is None:
        return _project_page(project_id)
    return redirect(url_for('main.index', season=request.form.get('season_id')))


@projects_bp.route('/<int:project_id>/move', methods=['POST'])
@login_required
def move(project_id):
    """Move what was ticked in a project."""
    moved = flash_op('move_parts', {
        'part_ids': request.form.getlist('part'), 'printed_part_ids': request.form.getlist('print'),
        'bought_item_ids': request.form.getlist('item'),
        **form_data(['project_id', 'category'])})
    if moved:
        flash(f'Moved {moved.count} part{"s" if moved.count != 1 else ""}', 'success')
    return _project_page(project_id)
