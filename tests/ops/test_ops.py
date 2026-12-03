"""Tests for the registered ops, run through the funnel as the web UI would."""
import pytest

from web.models import Material, Project, Tool
from web.ops import (
    SOURCE_WEB, FileOutput, OpConflict, OpContext, OpInvalid, OpNotFound, run_op,
)
from web.services.settings_service import SettingsService

WEB = OpContext(source=SOURCE_WEB)

EMPTY_OPERATIONS = {
    'drill_holes': [], 'circular_cuts': [], 'hexagonal_cuts': [], 'line_cuts': []
}


def run(name, data=None):
    return run_op(name, data, WEB)


class TestProjectOps:

    def test_list_projects(self, app, sample_project):
        projects = run('list_projects').projects
        assert [p.name for p in projects] == ['Test Project']

    def test_get_project(self, app, sample_project):
        project = run('get_project', {'project_id': sample_project.id})
        assert project.name == 'Test Project'
        assert project.project_type == 'drill'
        assert len(project.operations.drill_holes) == 2
        assert project.created_at is not None

    def test_get_project_serializes_to_json(self, app, sample_tube_project):
        data = run('get_project', {'project_id': sample_tube_project.id}).model_dump(mode='json')
        assert data['working_length'] == 24.0
        assert data['tube_orientation'] == 'wide'
        assert data['tube_void_skip'] is True
        assert set(data['operations']) == set(EMPTY_OPERATIONS)
        assert isinstance(data['modified_at'], str)

    def test_get_project_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('get_project', {'project_id': 'nonexistent'})

    def test_project_without_operations_reads_as_empty(self, app):
        project = run('create_project', {'name': 'Empty', 'project_type': 'cut'})
        assert project.operations.model_dump() == EMPTY_OPERATIONS

    def test_create_project(self, app, sample_material):
        project = run('create_project', {
            'name': 'Gusset', 'project_type': 'drill', 'material_id': sample_material.id
        })
        assert Project.query.get(project.id).material_id == sample_material.id

    def test_create_project_blank_material_is_none(self, app):
        project = run('create_project', {
            'name': 'Gusset', 'project_type': 'drill', 'material_id': ''
        })
        assert project.material_id is None

    def test_create_project_rejects_unknown_type(self, app):
        with pytest.raises(OpInvalid, match='project_type'):
            run('create_project', {'name': 'Gusset', 'project_type': 'laser'})

    def test_update_project_changes_only_sent_fields(self, app, sample_project):
        updated = run('update_project', {'project_id': sample_project.id, 'name': 'Renamed'})
        assert updated.name == 'Renamed'
        assert updated.material_id == sample_project.material_id
        assert len(updated.operations.drill_holes) == 2

    def test_update_project_replaces_operations(self, app, sample_project):
        hole = {'id': 'new', 'type': 'single', 'x': 3.0, 'y': 3.0}
        run('update_project', {
            'project_id': sample_project.id,
            'operations': {**EMPTY_OPERATIONS, 'drill_holes': [hole]},
        })
        assert Project.query.get(sample_project.id).operations['drill_holes'] == [hole]

    def test_update_project_null_clears_material(self, app, sample_project):
        updated = run('update_project', {'project_id': sample_project.id, 'material_id': None})
        assert updated.material_id is None

    def test_update_project_rejects_server_owned_fields(self, app, sample_project):
        with pytest.raises(OpInvalid, match='modified_at'):
            run('update_project', {'project_id': sample_project.id, 'modified_at': 'now'})

    def test_update_project_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('update_project', {'project_id': 'nonexistent', 'name': 'X'})

    def test_duplicate_project(self, app, sample_project):
        copy = run('duplicate_project', {'project_id': sample_project.id})
        assert copy.id != sample_project.id
        assert copy.name == 'Test Project (Copy)'
        assert len(copy.operations.drill_holes) == 2

    def test_delete_project(self, app, sample_project):
        project_id = sample_project.id
        assert run('delete_project', {'project_id': project_id}).deleted is True
        assert Project.query.get(project_id) is None

    def test_delete_project_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('delete_project', {'project_id': 'nonexistent'})


class TestGCodeOps:

    def test_preview_project(self, app, sample_project, machine_settings):
        svg = run('preview_project', {'project_id': sample_project.id}).svg
        assert svg.startswith('<svg')

    def test_preview_project_with_unsaved_operations(self, app, sample_project, machine_settings):
        saved = run('preview_project', {'project_id': sample_project.id}).svg
        unsaved = run('preview_project', {
            'project_id': sample_project.id,
            'operations': {**EMPTY_OPERATIONS,
                           'drill_holes': [{'id': 'c', 'type': 'single', 'x': 7.0, 'y': 7.0}]},
            'coords_mode': 'feature',
        }).svg
        assert unsaved.startswith('<svg')
        assert unsaved != saved

    def test_preview_project_rejects_unknown_coords_mode(self, app, sample_project):
        with pytest.raises(OpInvalid, match='coords_mode'):
            run('preview_project', {'project_id': sample_project.id, 'coords_mode': 'all'})

    def test_preview_projects_skips_unknown_ids(self, app, sample_project, machine_settings):
        previews = run('preview_projects', {
            'project_ids': [sample_project.id, 'nonexistent']
        }).previews
        assert len(previews) == 1
        assert previews[0].name == 'Test Project'
        assert previews[0].svg.startswith('<svg')

    def test_preview_projects_needs_at_least_one_id(self, app):
        with pytest.raises(OpInvalid):
            run('preview_projects', {'project_ids': []})

    def test_validate_valid_project(self, app, sample_project, machine_settings):
        result = run('validate_project', {'project_id': sample_project.id})
        assert result.valid is True
        assert result.errors == []

    def test_validate_invalid_project(self, app, machine_settings):
        project = run('create_project', {'name': 'Invalid', 'project_type': 'drill'})
        result = run('validate_project', {'project_id': project.id})
        assert result.valid is False
        assert 'No material selected' in result.errors

    def test_get_cutting_params(self, app, sample_material, sample_tool):
        params = run('get_cutting_params', {
            'material_id': sample_material.id, 'tool_id': sample_tool.id
        })
        assert params.spindle_speed == 1000
        assert params.pecking_depth == 0.05
        assert params.material_depth == 0.125

    def test_get_cutting_params_missing_combination(self, app, sample_tube_material, sample_end_mill):
        with pytest.raises(OpNotFound, match='Cutting parameters'):
            run('get_cutting_params', {
                'material_id': sample_tube_material.id, 'tool_id': sample_end_mill.id
            })

    def test_generate_gcode(self, app, sample_project, machine_settings, general_settings):
        result = run('generate_gcode', {'project_id': sample_project.id})
        assert 'G90' in result.main_gcode
        assert result.project_name

    def test_generate_gcode_needs_material_and_tool(self, app, sample_tool):
        project = run('create_project', {
            'name': 'No Material', 'project_type': 'drill', 'drill_tool_id': sample_tool.id
        })
        with pytest.raises(OpInvalid, match='material'):
            run('generate_gcode', {'project_id': project.id})

    def test_download_gcode_returns_a_file(self, app, sample_project, machine_settings, general_settings):
        result = run('download_gcode', {'project_id': sample_project.id})
        assert isinstance(result, FileOutput)
        assert result.filename.endswith('.zip')
        assert result.mimetype == 'application/zip'
        assert result.content[:2] == b'PK'


class TestMaterialOps:

    def test_list_materials(self, app, sample_material):
        materials = run('list_materials').materials
        assert materials[0].display_name == 'Test Aluminum 1/8"'
        assert materials[0].thickness == 0.125

    def test_cutting_parameters_keep_their_number_types(self, app, sample_material):
        standards = run('get_material', {'material_id': sample_material.id}).gcode_standards
        assert isinstance(standards['drill']['0.125']['spindle_speed'], int)
        assert isinstance(standards['drill']['0.125']['feed_rate'], float)

    def test_get_material_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('get_material', {'material_id': 'nonexistent'})

    def test_create_material_coerces_form_strings(self, app):
        run('create_material', {
            'id': 'poly_025', 'display_name': 'Poly 1/4"', 'base_material': 'polycarbonate',
            'form': 'sheet', 'thickness': '0.25',
        })
        assert Material.query.get('poly_025').thickness == 0.25

    def test_create_material_rejects_duplicate_id(self, app, sample_material):
        with pytest.raises(OpConflict):
            run('create_material', {
                'id': sample_material.id, 'display_name': 'Again',
                'base_material': 'aluminum', 'form': 'sheet',
            })

    def test_create_material_rejects_non_numeric_thickness(self, app):
        with pytest.raises(OpInvalid, match='thickness'):
            run('create_material', {
                'id': 'bad', 'display_name': 'Bad', 'base_material': 'aluminum',
                'form': 'sheet', 'thickness': 'thick',
            })

    def test_update_material(self, app, sample_material):
        updated = run('update_material', {
            'material_id': sample_material.id, 'display_name': 'Renamed', 'thickness': None,
        })
        assert updated.display_name == 'Renamed'
        assert updated.thickness is None
        assert updated.base_material == 'aluminum'
        assert 'drill' in updated.gcode_standards

    def test_delete_material(self, app, sample_material):
        run('delete_material', {'material_id': sample_material.id})
        assert Material.query.get(sample_material.id) is None

    def test_delete_material_in_use(self, app, sample_project):
        with pytest.raises(OpConflict, match='in use'):
            run('delete_material', {'material_id': sample_project.material_id})

    def test_delete_material_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('delete_material', {'material_id': 'nonexistent'})


class TestCuttingParamsTableOps:

    DRILL = {'material_id': 'test_aluminum_0125', 'tool_type': 'drill', 'size': '0.125'}

    def change(self, param, value, **overrides):
        return {**self.DRILL, 'param': param, 'value': value, **overrides}

    def update(self, *changes):
        return run('update_cutting_params', {'changes': list(changes)})

    def stored(self, material_id='test_aluminum_0125'):
        return Material.query.get(material_id).gcode_standards

    def test_table_lists_columns_tools_and_materials(self, app, sample_material, sample_tool):
        table = run('get_cutting_params_table')
        drill = table.tool_types[0]
        assert drill.key == 'drill'
        assert [p.name for p in drill.params] == [
            'spindle_speed', 'feed_rate', 'plunge_rate', 'pecking_depth']
        assert drill.depth_param == 'pecking_depth'
        assert [(t.size, t.description) for t in drill.tools] == [('0.125', '1/8" test drill')]
        assert [t.tools for t in table.tool_types[1:]] == [[], []]
        material = table.materials[0]
        assert material.gcode_standards['drill']['0.125']['feed_rate'] == 2.0
        assert material.depth_known is True

    def test_table_depth_adds_drill_tip_and_cut_through_buffer(
            self, app, sample_material, sample_tool, sample_end_mill, general_settings):
        Tool.query.get(sample_tool.id).tip_compensation = 0.05
        general_settings.cut_through_buffer = 0.02
        depths = run('get_cutting_params_table').materials[0].cut_depths
        assert depths['drill']['0.125'] == pytest.approx(0.175)
        assert depths['end_mill_1flute']['0.125'] == pytest.approx(0.145)

    def test_table_flags_a_material_with_no_thickness(self, app, sample_material, sample_tool):
        Material.query.get(sample_material.id).thickness = None
        material = run('get_cutting_params_table').materials[0]
        assert material.depth_known is False
        assert material.cut_depths['drill']['0.125'] == 0.125

    def test_table_lists_one_tool_per_size(self, app, sample_material, sample_tool):
        run('create_tool', {'tool_type': 'drill', 'size': 0.125, 'description': 'Spare'})
        assert len(run('get_cutting_params_table').tool_types[0].tools) == 1

    def test_update_changes_only_the_named_parameters(self, app, sample_material, sample_tool):
        table = self.update(self.change('feed_rate', 3.5))
        assert table.materials[0].gcode_standards['drill']['0.125']['feed_rate'] == 3.5
        assert self.stored() == {
            'drill': {'0.125': {
                'spindle_speed': 1000, 'feed_rate': 3.5, 'plunge_rate': 1.0, 'pecking_depth': 0.05}},
            'end_mill_1flute': {'0.125': {
                'spindle_speed': 12000, 'feed_rate': 12.0, 'plunge_rate': 2.0, 'pass_depth': 0.025}},
        }

    def test_update_spans_materials(self, app, sample_material, sample_tube_material, sample_tool):
        self.update(
            self.change('feed_rate', 3.0),
            self.change('feed_rate', 4.0, material_id='test_tube_2x1'),
        )
        assert self.stored()['drill']['0.125']['feed_rate'] == 3.0
        assert self.stored('test_tube_2x1')['drill']['0.125']['feed_rate'] == 4.0

    def test_update_keeps_spindle_speed_whole(self, app, sample_material, sample_tool):
        self.update(self.change('spindle_speed', 6500.4))
        speed = self.stored()['drill']['0.125']['spindle_speed']
        assert speed == 6500 and isinstance(speed, int)

    def test_update_sets_a_new_row(self, app, sample_tube_material, sample_end_mill):
        row = {'material_id': 'test_tube_2x1', 'tool_type': 'end_mill_1flute', 'size': '0.125'}
        values = {'spindle_speed': 11000, 'feed_rate': 25.0, 'plunge_rate': 6.5, 'pass_depth': 0.045}
        self.update(*[{**row, 'param': param, 'value': value} for param, value in values.items()])
        assert self.stored('test_tube_2x1')['end_mill_1flute']['0.125'] == values

    def test_update_clearing_a_whole_row_removes_it(self, app, sample_material, sample_tool):
        self.update(*[
            self.change(param, None)
            for param in ['spindle_speed', 'feed_rate', 'plunge_rate', 'pecking_depth']
        ])
        assert 'drill' not in self.stored()
        assert 'end_mill_1flute' in self.stored()

    def test_update_rejects_a_half_set_row(self, app, sample_material, sample_tool):
        with pytest.raises(OpInvalid) as error:
            self.update(self.change('feed_rate', None))
        assert error.value.details == [
            {'field': 'changes.0', 'message': 'Also set Feed Rate, or clear the whole row'}]
        assert self.stored()['drill']['0.125']['feed_rate'] == 2.0

    def test_update_is_all_or_nothing(self, app, sample_material, sample_tool):
        with pytest.raises(OpInvalid) as error:
            self.update(
                self.change('feed_rate', 9.0),
                self.change('feed_rate', 9.0, material_id='nonexistent'),
                self.change('feed_rate', 9.0, size='0.5'),
                self.change('pass_depth', 0.1),
            )
        assert [d['field'] for d in error.value.details] == ['changes.1', 'changes.2', 'changes.3']
        assert self.stored()['drill']['0.125']['feed_rate'] == 2.0

    @pytest.mark.parametrize('value', [0, -1, 'fast'])
    def test_update_rejects_values_that_are_not_positive_numbers(
            self, app, sample_material, sample_tool, value):
        with pytest.raises(OpInvalid) as error:
            self.update(self.change('feed_rate', value))
        assert error.value.details[0]['field'] == 'changes.0.value'

    def test_update_needs_at_least_one_change(self, app):
        with pytest.raises(OpInvalid):
            run('update_cutting_params', {'changes': []})


class TestToolOps:

    def test_list_tools(self, app, sample_tool, sample_end_mill):
        assert len(run('list_tools').tools) == 2

    def test_list_tools_by_type(self, app, sample_tool, sample_end_mill):
        tools = run('list_tools', {'tool_type': 'drill'}).tools
        assert [t.tool_type for t in tools] == ['drill']

    def test_create_tool(self, app):
        tool = run('create_tool', {'tool_type': 'end_mill_2flute', 'size': '0.25'})
        assert tool.size == 0.25
        assert tool.size_unit == 'in'
        assert tool.tip_compensation == 0.0

    def test_create_tool_rejects_unknown_type(self, app):
        with pytest.raises(OpInvalid, match='tool_type'):
            run('create_tool', {'tool_type': 'laser', 'size': 0.25})

    def test_update_tool(self, app, sample_tool):
        updated = run('update_tool', {'tool_id': sample_tool.id, 'tip_compensation': 0.04})
        assert updated.tip_compensation == 0.04
        assert updated.description == '1/8" test drill'

    def test_update_tool_not_found(self, app):
        with pytest.raises(OpNotFound):
            run('update_tool', {'tool_id': 999, 'description': 'X'})

    def test_delete_tool(self, app, sample_tool):
        tool_id = sample_tool.id
        run('delete_tool', {'tool_id': tool_id})
        assert Tool.query.get(tool_id) is None


class TestSettingsOps:

    def test_get_machine_settings(self, app, machine_settings):
        settings = run('get_machine_settings')
        assert settings.name == 'Test CNC'
        assert settings.max_x == 15.0
        assert settings.supports_subroutines is True

    def test_update_machine_settings_changes_only_sent_fields(self, app, machine_settings):
        updated = run('update_machine_settings', {'max_x': '20.0', 'supports_subroutines': False})
        assert updated.max_x == 20.0
        assert updated.supports_subroutines is False
        assert updated.name == 'Test CNC'

    def test_update_machine_settings_rejects_unknown_field(self, app, machine_settings):
        with pytest.raises(OpInvalid, match='supports_loops'):
            run('update_machine_settings', {'supports_loops': True})

    def test_get_general_settings(self, app, general_settings):
        settings = run('get_general_settings')
        assert settings.safety_height == 0.5
        assert settings.spindle_warmup_seconds == 2

    def test_update_general_settings(self, app, general_settings):
        updated = run('update_general_settings', {'safety_height': 1.0, 'travel_height': None})
        assert updated.safety_height == 1.0
        assert updated.travel_height == 0.2

    def test_update_general_settings_saves_arc_slowdown(self, app, general_settings):
        run('update_general_settings', {'arc_slowdown_enabled': False, 'arc_feed_factor': 0.6})
        settings = SettingsService.get_general_settings()
        assert settings.arc_slowdown_enabled is False
        assert settings.arc_feed_factor == 0.6

    def test_every_general_setting_round_trips(self, app, general_settings):
        """A field in the schema that the service forgets to save fails here."""
        values = {
            'safety_height': 0.6, 'travel_height': 0.3, 'spindle_warmup_seconds': 4,
            'circle_lead_in_type': 'ramp', 'hexagon_lead_in_type': 'none',
            'line_lead_in_type': 'none', 'ramp_angle': 4.0, 'helix_pitch': 0.05,
            'first_pass_feed_factor': 0.6, 'max_stepdown_factor': 0.4,
            'corner_slowdown_enabled': False, 'corner_feed_factor': 0.4,
            'arc_slowdown_enabled': False, 'arc_feed_factor': 0.7,
            'allow_negative_coordinates': True, 'cut_through_buffer': 0.02,
        }
        assert set(values) == set(run('get_general_settings').model_dump())
        run('update_general_settings', values)
        assert run('get_general_settings').model_dump() == values

    def test_every_machine_setting_round_trips(self, app, machine_settings):
        values = {
            'name': 'New CNC', 'max_x': 24.0, 'max_y': 12.0, 'units': 'mm',
            'controller_type': 'grbl', 'supports_subroutines': False,
            'supports_canned_cycles': False, 'gcode_base_path': 'D:\\GCode',
        }
        assert set(values) == set(run('get_machine_settings').model_dump())
        run('update_machine_settings', values)
        assert run('get_machine_settings').model_dump() == values
