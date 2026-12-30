"""Projects on the parts page: opening one, its form posts, and moving parts between them. All data
access goes through ops."""
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from web.auth import login_required
from web.ops.web_adapter import flash_op, form_data
from web.routes.parts_page import by_category, onshape_urls, page_frame

projects_bp = Blueprint('projects', __name__)


def _project_page(project_id):
    return redirect(url_for('projects.view', project_id=project_id))


@projects_bp.route('/<int:project_id>')
@login_required
def view(project_id):
    """The parts page, inside a project: a folder for each category."""
    frame = page_frame(project_id)
    if not frame['project']:
        abort(404)
    inside = [[part for part in parts if part.project.id == project_id]
              for parts in (frame['parts'], frame['prints'])]
    return render_template('project.html', **frame, folders=by_category(*inside),
                           project_prints=inside[1], onshape_urls=onshape_urls())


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
    """Move the parts that were ticked in a project."""
    moved = flash_op('move_parts', {
        'part_ids': request.form.getlist('part'), 'printed_part_ids': request.form.getlist('print'),
        **form_data(['project_id', 'category'])})
    if moved:
        flash(f'Moved {moved.count} part{"s" if moved.count != 1 else ""}', 'success')
    return _project_page(project_id)
