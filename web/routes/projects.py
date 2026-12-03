"""Project routes - pages and form posts. All data access goes through ops."""
import json

from flask import Blueprint, render_template, redirect, url_for, abort

from web.auth import login_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

projects_bp = Blueprint('projects', __name__)


@projects_bp.route('/new')
@login_required
def new():
    """New project form."""
    materials = run_web_op('list_materials').materials
    return render_template('project/new.html', materials=materials)


@projects_bp.route('/create', methods=['POST'])
@login_required
def create():
    """Create a new project and redirect to edit."""
    data = {'name': 'Untitled Project', 'project_type': 'drill'}
    data.update(form_data(['name', 'project_type', 'material_id']))

    project = flash_op('create_project', data)
    if not project:
        return redirect(url_for('projects.new'))
    return redirect(url_for('projects.edit', project_id=project.id))


@projects_bp.route('/<project_id>')
@login_required
def edit(project_id):
    """Project editor page."""
    try:
        project = run_web_op('get_project', {'project_id': project_id})
    except OpNotFound:
        abort(404)

    materials = run_web_op('list_materials').materials
    tools = run_web_op('list_tools').tools
    machine = run_web_op('get_machine_settings')

    return render_template('project/edit.html',
        project=project,
        project_json=project.model_dump_json(),
        materials_json=json.dumps({m.id: m.model_dump() for m in materials}),
        tools_json=json.dumps([t.model_dump() for t in tools]),
        machine_json=machine.model_dump_json()
    )


@projects_bp.route('/<project_id>/delete', methods=['POST'])
@login_required
def delete(project_id):
    """Delete a project."""
    flash_op('delete_project', {'project_id': project_id}, 'Project deleted')
    return redirect(url_for('main.index'))


@projects_bp.route('/<project_id>/duplicate', methods=['POST'])
@login_required
def duplicate(project_id):
    """Duplicate a project."""
    data = {'project_id': project_id, **form_data(['name'])}
    new_project = flash_op('duplicate_project', data, 'Project duplicated')
    if not new_project:
        return redirect(url_for('main.index'))
    return redirect(url_for('projects.edit', project_id=new_project.id))
