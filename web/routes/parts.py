"""Part routes - the part page and its form posts. All data access goes through ops."""
from flask import Blueprint, render_template, redirect, url_for, abort

from web.auth import login_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

parts_bp = Blueprint('parts', __name__)

PART_FIELDS = ['name', 'category', 'material_id', 'working_length']


def _part_page(part_id):
    return redirect(url_for('parts.view', part_id=part_id))


@parts_bp.route('/<part_id>')
@login_required
def view(part_id):
    """Part page: the part, its jobs in run order, and what can be done with them."""
    try:
        part = run_web_op('get_part', {'part_id': part_id})
    except OpNotFound:
        abort(404)

    seasons = run_web_op('list_seasons')
    tools = run_web_op('list_tools').tools
    return render_template(
        'part/view.html',
        part=part,
        materials=run_web_op('list_materials').materials,
        categories=run_web_op('list_categories').categories,
        tools={tool.id: tool for tool in tools},
        drills=[tool for tool in tools if tool.tool_type == 'drill'],
        end_mills=[tool for tool in tools if tool.tool_type != 'drill'],
        # Parts a job can be moved to: the others in this part's season
        other_parts=[
            other for other in run_web_op('list_parts', {'season_id': part.season.id}).parts
            if other.id != part.id
        ],
        current_season=next(
            (season for season in seasons.seasons if season.id == seasons.current_season_id), None),
    )


@parts_bp.route('/create', methods=['POST'])
@login_required
def create():
    """Create a part and open it."""
    part = flash_op('create_part', form_data(PART_FIELDS + ['season_id']))
    if not part:
        return redirect(url_for('main.index'))
    return _part_page(part.id)


@parts_bp.route('/<part_id>/update', methods=['POST'])
@login_required
def update(part_id):
    """Save the part form. A blank material or tube length clears it."""
    data = {'part_id': part_id, **form_data(['name', 'category'])}
    data.update(form_data(['material_id', 'working_length'], blank_as_none=True))
    flash_op('update_part', data, 'Part saved')
    return _part_page(part_id)


@parts_bp.route('/<part_id>/duplicate', methods=['POST'])
@login_required
def duplicate(part_id):
    """Copy a part, optionally into another season, and open the copy."""
    data = {'part_id': part_id, **form_data(['season_id'])}
    copy = flash_op('duplicate_part', data, 'Part duplicated')
    return _part_page(copy.id if copy else part_id)


@parts_bp.route('/<part_id>/delete', methods=['POST'])
@login_required
def delete(part_id):
    """Delete a part and its jobs."""
    if flash_op('delete_part', {'part_id': part_id}, 'Part deleted') is None:
        return _part_page(part_id)
    return redirect(url_for('main.index'))


# --- Jobs ---

@parts_bp.route('/<part_id>/jobs/create', methods=['POST'])
@login_required
def create_job(part_id):
    """Add a job to a part: empty, or a copy of one of its jobs."""
    data = {'part_id': part_id, **form_data(['name', 'job_type', 'tool_id', 'copy_from_job_id'])}
    flash_op('create_job', data, 'Job added')
    return _part_page(part_id)


@parts_bp.route('/<part_id>/jobs/<job_id>/update', methods=['POST'])
@login_required
def update_job(part_id, job_id):
    """Save a job's name and tool. A blank tool clears it."""
    data = {'job_id': job_id, **form_data(['name'])}
    data.update(form_data(['tool_id'], blank_as_none=True))
    flash_op('update_job', data, 'Job saved')
    return _part_page(part_id)


@parts_bp.route('/<part_id>/jobs/<job_id>/move', methods=['POST'])
@login_required
def move_job(part_id, job_id):
    """Move a job to another part and open that part."""
    job = flash_op('move_job', {'job_id': job_id, **form_data(['part_id'])}, 'Job moved')
    return _part_page(job.part_id if job else part_id)


@parts_bp.route('/<part_id>/jobs/<job_id>/delete', methods=['POST'])
@login_required
def delete_job(part_id, job_id):
    """Delete a job."""
    flash_op('delete_job', {'job_id': job_id}, 'Job deleted')
    return _part_page(part_id)
