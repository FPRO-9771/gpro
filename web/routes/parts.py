"""Part routes - the part screen and its form posts. All data access goes through ops.

Editing a part's jobs, and moving, copying and deleting them, is done by the
screen's editor through the ops API, not through routes here.
"""
from flask import Blueprint, render_template, redirect, url_for, abort

from web.auth import login_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

parts_bp = Blueprint('parts', __name__)

PART_FIELDS = ['name', 'project_id', 'category', 'material_id', 'working_length', 'tube_axis']


def _part_page(part_id):
    return redirect(url_for('parts.view', part_id=part_id))


@parts_bp.route('/<part_id>')
@login_required
def view(part_id):
    """Part screen: the part's jobs, operations and points beside one drawing of them all."""
    try:
        part = run_web_op('get_part', {'part_id': part_id})
    except OpNotFound:
        abort(404)

    tools = run_web_op('list_tools').tools
    materials = run_web_op('list_materials').materials
    material = next((m for m in materials if m.id == part.material_id), None)
    return render_template(
        'part/view.html',
        part=part,
        material=material,
        onshape_link=run_web_op('get_onshape_link', {'part_id': part_id}).link,
        materials=materials,
        projects=run_web_op('list_projects').projects,
        is_tube=bool(material and material.form == 'tube'),
        categories=run_web_op('list_categories').categories,
        drills=[tool for tool in tools if tool.tool_type == 'drill'],
        end_mills=[tool for tool in tools if tool.tool_type != 'drill'],
        # Parts a job can be moved to: the others in this part's season
        other_parts=[
            other for other in run_web_op('list_parts', {'season_id': part.season.id}).parts
            if other.id != part.id
        ],
        # What the editor (static/js/part-editor.js) starts from
        editor_data={
            'part': part.model_dump(mode='json'),
            'tools': [tool.model_dump(mode='json') for tool in tools],
            'material': material.model_dump(mode='json', include={'id', 'display_name', 'form'})
            if material else None,
        },
    )


@parts_bp.route('/create', methods=['POST'])
@login_required
def create():
    """Create a part and open it."""
    part = flash_op('create_part', form_data(PART_FIELDS))
    if not part:
        return redirect(url_for('main.index'))
    return _part_page(part.id)


@parts_bp.route('/<part_id>/update', methods=['POST'])
@login_required
def update(part_id):
    """Save the part form. A blank material or tube length clears it."""
    data = {'part_id': part_id, **form_data(['name', 'project_id', 'category', 'tube_axis'])}
    data.update(form_data(['material_id', 'working_length'], blank_as_none=True))
    flash_op('update_part', data, 'Part saved')
    return _part_page(part_id)


@parts_bp.route('/<part_id>/duplicate', methods=['POST'])
@login_required
def duplicate(part_id):
    """Copy a part, optionally into another project, and open the copy."""
    data = {'part_id': part_id, **form_data(['project_id'])}
    copy = flash_op('duplicate_part', data, 'Part duplicated')
    return _part_page(copy.id if copy else part_id)


@parts_bp.route('/<part_id>/delete', methods=['POST'])
@login_required
def delete(part_id):
    """Delete a part and its jobs, and go to the project it was in."""
    try:
        project = run_web_op('get_part', {'part_id': part_id}).project
    except OpNotFound:
        abort(404)
    if flash_op('delete_part', {'part_id': part_id}, 'Part deleted. It can be restored from Deleted Parts') is None:
        return _part_page(part_id)
    return redirect(url_for('projects.view', project_id=project.id))


@parts_bp.route('/deleted')
@login_required
def deleted():
    """Deleted parts, each with a button to put it back."""
    return render_template('part/deleted.html', parts=run_web_op('list_deleted_parts').parts)


@parts_bp.route('/deleted/<part_id>/restore', methods=['POST'])
@login_required
def restore(part_id):
    """Put a deleted part back and open it."""
    if flash_op('restore_part', {'part_id': part_id}, 'Part restored') is None:
        return redirect(url_for('parts.deleted'))
    return _part_page(part_id)


# --- Jobs ---

@parts_bp.route('/<part_id>/jobs/create', methods=['POST'])
@login_required
def create_job(part_id):
    """Add an empty job to a part."""
    data = {'part_id': part_id, **form_data(['name', 'job_type', 'tool_id', 'tube_side'])}
    flash_op('create_job', data, 'Job added')
    return _part_page(part_id)


@parts_bp.route('/<part_id>/cut-off', methods=['POST'])
@login_required
def cut_off(part_id):
    """Tube parts: add a cut across each of the four sides."""
    data = {'part_id': part_id, **form_data(['x', 'keep', 'tool_id'])}
    flash_op('cut_off_tube', data, 'A cut was added to each side')
    return _part_page(part_id)
