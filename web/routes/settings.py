"""Settings routes - pages and form posts. All data access goes through ops."""
from flask import Blueprint, render_template, request, redirect, url_for, flash

from src.constants import CUTTING_PARAMS, TOOL_TYPE_INFO
from web.auth import login_required, mentor_required
from web.ops import OpNotFound
from web.ops.web_adapter import flash_op, form_data, run_web_op

settings_bp = Blueprint('settings', __name__)

MATERIAL_FIELDS = ['display_name', 'base_material', 'form',
                   'thickness', 'outer_width', 'outer_height', 'wall_thickness']

# What people see for each thing that calls Onshape (`spending` in web/ops)
ACTIONS = {
    'upload': 'Upload a part', 'update': 'Update a part', 'read_part': "Read a part's shape", 'load_parts': "Load a document's parts",
    'load_pictures': 'Get pictures', 'copy_folders': 'Refresh folders',
    'get_model': 'Get a model to print', 'check_prints': 'Check prints for changes', 'other': 'Other',
}


def _tools_by_type():
    """Template variables listing the tools of each type."""
    return {
        'drills': run_web_op('list_tools', {'tool_type': 'drill'}).tools,
        'end_mills_1flute': run_web_op('list_tools', {'tool_type': 'end_mill_1flute'}).tools,
        'end_mills_2flute': run_web_op('list_tools', {'tool_type': 'end_mill_2flute'}).tools,
    }


def _gcode_standards_from_form():
    """Read the cutting parameter grid, whose inputs are named
    "<tool_type>_<size>_<param>", e.g. "drill_0.125_spindle_speed"."""
    gcode_standards = {}
    for key, value in request.form.items():
        if not value:
            continue
        for tool_type, info in TOOL_TYPE_INFO.items():
            if not key.startswith(f'{tool_type}_'):
                continue
            for param in info['params']:
                if key.endswith(f'_{param}'):
                    size_key = key[len(tool_type) + 1:-(len(param) + 1)]
                    number = int(float(value)) if CUTTING_PARAMS[param]['integer'] else float(value)
                    gcode_standards.setdefault(tool_type, {}).setdefault(size_key, {})[param] = number
                    break
    return gcode_standards


@settings_bp.route('/')
@login_required
def index():
    """Settings dashboard."""
    return render_template('settings/index.html')


# --- Materials ---

@settings_bp.route('/materials')
@login_required
def materials():
    """List all materials."""
    materials_list = run_web_op('list_materials').materials
    return render_template('settings/materials.html', materials=materials_list)


@settings_bp.route('/materials/compare')
@login_required
def compare_materials():
    """Every material's cutting parameters in one editable table."""
    table = run_web_op('get_cutting_params_table')
    return render_template('settings/materials_compare.html', table_json=table.model_dump_json())


@settings_bp.route('/materials/create', methods=['POST'])
@login_required
def create_material():
    """Create a new material."""
    flash_op('create_material', form_data(['id'] + MATERIAL_FIELDS), 'Material created')
    return redirect(url_for('settings.materials'))


@settings_bp.route('/materials/<material_id>/edit')
@login_required
def edit_material(material_id):
    """Edit material form."""
    try:
        material = run_web_op('get_material', {'material_id': material_id})
    except OpNotFound:
        flash('Material not found', 'error')
        return redirect(url_for('settings.materials'))

    tool_types = run_web_op('get_cutting_params_table').tool_types
    return render_template('settings/material_edit.html', material=material, tool_types=tool_types)


@settings_bp.route('/materials/<material_id>/update', methods=['POST'])
@login_required
def update_material(material_id):
    """Update a material."""
    try:
        gcode_standards = _gcode_standards_from_form()
    except ValueError:
        flash('Cutting parameters must be numbers', 'error')
        return redirect(url_for('settings.edit_material', material_id=material_id))

    data = {
        'material_id': material_id,
        **form_data(MATERIAL_FIELDS[:3]),
        **form_data(MATERIAL_FIELDS[3:], blank_as_none=True),
        'gcode_standards': gcode_standards,
    }
    flash_op('update_material', data, 'Material updated')
    return redirect(url_for('settings.materials'))


@settings_bp.route('/materials/<material_id>/delete', methods=['POST'])
@login_required
def delete_material(material_id):
    """Delete a material."""
    flash_op('delete_material', {'material_id': material_id}, 'Material deleted')
    return redirect(url_for('settings.materials'))


# --- Machine Settings ---

@settings_bp.route('/machine')
@login_required
def machine():
    """Machine settings form."""
    return render_template('settings/machine.html', settings=run_web_op('get_machine_settings'))


@settings_bp.route('/machine/save', methods=['POST'])
@login_required
def machine_save():
    """Save machine settings."""
    data = form_data(
        ['name', 'max_x', 'max_y', 'units', 'controller_type', 'gcode_base_path'],
        checkboxes=['supports_subroutines', 'supports_canned_cycles'],
    )
    flash_op('update_machine_settings', data, 'Machine settings saved')
    return redirect(url_for('settings.machine'))


# --- General Settings ---

@settings_bp.route('/general')
@login_required
def general():
    """General settings form."""
    return render_template('settings/general.html', settings=run_web_op('get_general_settings'))


@settings_bp.route('/general/save', methods=['POST'])
@login_required
def save_general():
    """Save general settings."""
    data = form_data(
        ['safety_height', 'travel_height', 'spindle_warmup_seconds',
         'circle_lead_in_type', 'hexagon_lead_in_type', 'line_lead_in_type',
         'ramp_angle', 'first_pass_feed_factor',
         'max_stepdown_factor', 'corner_feed_factor', 'arc_feed_factor',
         'cut_through_buffer'],
        checkboxes=['corner_slowdown_enabled', 'arc_slowdown_enabled',
                    'allow_negative_coordinates'],
    )
    flash_op('update_general_settings', data, 'General settings saved')
    return redirect(url_for('settings.general'))


# --- Seasons and categories ---

@settings_bp.route('/seasons')
@login_required
def seasons():
    """Seasons and categories: how parts are filed."""
    season_list = run_web_op('list_seasons')
    return render_template(
        'settings/seasons.html',
        seasons=season_list.seasons,
        current_season_id=season_list.current_season_id,
        categories=run_web_op('list_categories').categories,
    )


@settings_bp.route('/seasons/create', methods=['POST'])
@login_required
def create_season():
    """Add a season."""
    flash_op('create_season', form_data(['name']), 'Season added')
    return redirect(url_for('settings.seasons'))


@settings_bp.route('/seasons/<int:season_id>/current', methods=['POST'])
@login_required
def set_current_season(season_id):
    """Make a season the current one."""
    flash_op('set_current_season', {'season_id': season_id}, 'Current season changed')
    return redirect(url_for('settings.seasons'))


@settings_bp.route('/categories/<int:category_id>/rename', methods=['POST'])
@login_required
def rename_category(category_id):
    """Rename a category."""
    data = {'category_id': category_id, **form_data(['name'])}
    flash_op('rename_category', data, 'Category renamed')
    return redirect(url_for('settings.seasons'))


# --- Tools ---

@settings_bp.route('/tools')
@login_required
def tools():
    """List all tools."""
    return render_template('settings/tools.html', **_tools_by_type())


@settings_bp.route('/tools/create', methods=['POST'])
@login_required
def create_tool():
    """Add a new tool."""
    data = form_data(['tool_type', 'size', 'size_unit', 'description', 'tip_compensation'])
    flash_op('create_tool', data, 'Tool added')
    return redirect(url_for('settings.tools'))


@settings_bp.route('/tools/<int:tool_id>/update', methods=['POST'])
@login_required
def update_tool(tool_id):
    """Update an existing tool."""
    data = {
        'tool_id': tool_id,
        **form_data(['description', 'tip_compensation'], blank_as_none=True),
    }
    flash_op('update_tool', data, 'Tool updated')
    return redirect(url_for('settings.tools'))


@settings_bp.route('/tools/<int:tool_id>/delete', methods=['POST'])
@login_required
def delete_tool(tool_id):
    """Delete a tool."""
    flash_op('delete_tool', {'tool_id': tool_id}, 'Tool deleted')
    return redirect(url_for('settings.tools'))


# --- Users (mentors only) ---

@settings_bp.route('/users')
@mentor_required
def users():
    """Everyone who may sign in."""
    return render_template('settings/users.html', users=run_web_op('list_users').users)


@settings_bp.route('/users/create', methods=['POST'])
@mentor_required
def create_user():
    """Add a user."""
    data = form_data(['name', 'email', 'username', 'password'], checkboxes=['is_mentor'])
    flash_op('create_user', data, 'User added')
    return redirect(url_for('settings.users'))


@settings_bp.route('/users/<int:user_id>/mentor', methods=['POST'])
@mentor_required
def set_user_mentor(user_id):
    """Make a user a mentor, or stop them being one."""
    data = {'user_id': user_id, 'is_mentor': request.form.get('is_mentor') == 'yes'}
    flash_op('update_user', data, 'User updated')
    return redirect(url_for('settings.users'))


@settings_bp.route('/users/<int:user_id>/password', methods=['POST'])
@mentor_required
def set_user_password(user_id):
    """Give a user a new password."""
    data = {'user_id': user_id, **form_data(['password'])}
    flash_op('set_user_password', data, 'Password set')
    return redirect(url_for('settings.users'))


@settings_bp.route('/users/<int:user_id>/delete', methods=['POST'])
@mentor_required
def delete_user(user_id):
    """Remove a user."""
    flash_op('delete_user', {'user_id': user_id}, 'User removed')
    return redirect(url_for('settings.users'))


# --- Onshape usage (mentors only) ---

@settings_bp.route('/onshape')
@mentor_required
def onshape_usage():
    """How many Onshape calls are left, and who used them."""
    return render_template('settings/onshape_usage.html', usage=run_web_op('get_onshape_usage'),
                           actions=ACTIONS)


@settings_bp.route('/onshape/limits', methods=['POST'])
@mentor_required
def update_onshape_allowance():
    """Change the yearly allowance and the daily limits."""
    data = form_data(['yearly_calls', 'renews_month', 'renews_day', 'daily_per_person', 'daily_team'])
    flash_op('update_onshape_allowance', data, 'Limits saved')
    return redirect(url_for('settings.onshape_usage'))


@settings_bp.route('/onshape/used', methods=['POST'])
@mentor_required
def set_onshape_calls_used():
    """Correct the count with Onshape's own."""
    flash_op('set_onshape_calls_used', form_data(['used']), 'Count corrected')
    return redirect(url_for('settings.onshape_usage'))


# --- 3D printers (mentors only) ---

PRINTER_FIELDS = ['name', 'ip_address', 'access_code', 'serial_number']


@settings_bp.route('/printers')
@mentor_required
def printers():
    """The team's 3D printers."""
    return render_template('settings/printers.html', printers=run_web_op('list_printers').printers,
                           helpers=run_web_op('list_print_helpers').helpers,
                           options=run_web_op('get_print_options'))


@settings_bp.route('/printers/create', methods=['POST'])
@mentor_required
def create_printer():
    """Add a printer."""
    flash_op('create_printer', form_data(PRINTER_FIELDS), 'Printer added')
    return redirect(url_for('settings.printers'))


@settings_bp.route('/printers/<int:printer_id>/update', methods=['POST'])
@mentor_required
def update_printer(printer_id):
    """Change a printer."""
    data = {'printer_id': printer_id, **form_data(PRINTER_FIELDS, blank_as_none=True)}
    flash_op('update_printer', data, 'Printer saved')
    return redirect(url_for('settings.printers'))


@settings_bp.route('/printers/<int:printer_id>/delete', methods=['POST'])
@mentor_required
def delete_printer(printer_id):
    """Remove a printer."""
    flash_op('delete_printer', {'printer_id': printer_id}, 'Printer removed')
    return redirect(url_for('settings.printers'))


@settings_bp.route('/print-helpers/<helper_id>/delete', methods=['POST'])
@mentor_required
def delete_print_helper(helper_id):
    """Stop a Mac from sending prints."""
    flash_op('delete_print_helper', {'helper_id': helper_id}, 'Mac removed')
    return redirect(url_for('settings.printers'))
