"""Tests for GCodeService."""
import io
import zipfile

import pytest

from src.gcode_generator import WebGCodeGenerator
from src.models import Source
from src.pattern_expander import expand_all_operations
from src.utils.gcode_reader import ARC, FEED, read_program
from tests import factories as f
from tests.services.test_operation_service import LEGACY_CUT, LEGACY_DRILL, convert
from web.extensions import db
from web.services.gcode_service import GCodeService
from web.services.settings_service import SettingsService
from web.models import Material


class TestGetGCodeParams:
    """Tests for get_gcode_params method."""

    def test_get_gcode_params_drill(self, app, sample_material):
        """Test getting G-code params for drill."""
        with app.app_context():
            material = Material.query.get(sample_material.id)
            params = GCodeService.get_gcode_params(material, 0.125, 'drill')

            assert params is not None
            assert params['spindle_speed'] == 1000
            assert params['feed_rate'] == 2.0
            assert params['plunge_rate'] == 1.0
            assert params['pecking_depth'] == 0.05
            assert params['material_depth'] == 0.125

    def test_get_gcode_params_end_mill(self, app, sample_material):
        """Test getting G-code params for end mill."""
        with app.app_context():
            material = Material.query.get(sample_material.id)
            params = GCodeService.get_gcode_params(material, 0.125, 'end_mill_1flute')

            assert params is not None
            assert params['spindle_speed'] == 12000
            assert params['feed_rate'] == 12.0
            assert params['pass_depth'] == 0.025

    def test_get_gcode_params_tube_material(self, app, sample_tube_material):
        """Test getting params for tube material uses wall_thickness."""
        with app.app_context():
            material = Material.query.get(sample_tube_material.id)
            params = GCodeService.get_gcode_params(material, 0.125, 'drill')

            assert params['material_depth'] == 0.125  # wall_thickness

    def test_get_gcode_params_not_found(self, app, sample_material):
        """Test getting params for non-existent tool size."""
        with app.app_context():
            material = Material.query.get(sample_material.id)
            params = GCodeService.get_gcode_params(material, 0.5, 'drill')  # 0.5 not defined
            assert params is None

    def test_get_gcode_params_no_material(self, app):
        """Test getting params with None material."""
        with app.app_context():
            params = GCodeService.get_gcode_params(None, 0.125, 'drill')
            assert params is None


class TestExpandOperations:
    """Tests for expand_operations method."""

    def test_expand_single_drill_holes(self, app):
        """Test expanding single drill holes."""
        with app.app_context():
            operations = {
                'drill_holes': [
                    {'id': 'h1', 'type': 'single', 'x': 1.0, 'y': 2.0},
                    {'id': 'h2', 'type': 'single', 'x': 3.0, 'y': 4.0}
                ],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            drill_points, circles, hexes, lines = GCodeService.expand_operations(operations)

            assert len(drill_points) == 2
            # drill_points are now tuples (x, y)
            assert drill_points[0] == (1.0, 2.0)
            assert drill_points[1] == (3.0, 4.0)

    def test_expand_linear_pattern_x_axis(self, app):
        """Test expanding linear pattern along X axis."""
        with app.app_context():
            operations = {
                'drill_holes': [
                    {'id': 'p1', 'type': 'pattern_linear', 'start_x': 1.0, 'start_y': 2.0,
                     'axis': 'x', 'spacing': 0.5, 'count': 3}
                ],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            drill_points, _, _, _ = GCodeService.expand_operations(operations)

            assert len(drill_points) == 3
            # drill_points are now tuples (x, y)
            assert drill_points[0] == (1.0, 2.0)
            assert drill_points[1] == (1.5, 2.0)
            assert drill_points[2] == (2.0, 2.0)

    def test_expand_linear_pattern_y_axis(self, app):
        """Test expanding linear pattern along Y axis."""
        with app.app_context():
            operations = {
                'drill_holes': [
                    {'id': 'p1', 'type': 'pattern_linear', 'start_x': 1.0, 'start_y': 2.0,
                     'axis': 'y', 'spacing': 0.5, 'count': 3}
                ],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            drill_points, _, _, _ = GCodeService.expand_operations(operations)

            assert len(drill_points) == 3
            # drill_points are now tuples (x, y)
            assert drill_points[0] == (1.0, 2.0)
            assert drill_points[1] == (1.0, 2.5)
            assert drill_points[2] == (1.0, 3.0)

    def test_expand_grid_pattern(self, app):
        """Test expanding grid pattern."""
        with app.app_context():
            operations = {
                'drill_holes': [
                    {'id': 'g1', 'type': 'pattern_grid', 'start_x': 1.0, 'start_y': 1.0,
                     'x_spacing': 1.0, 'y_spacing': 1.0, 'x_count': 2, 'y_count': 2}
                ],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            drill_points, _, _, _ = GCodeService.expand_operations(operations)

            assert len(drill_points) == 4
            # Grid should be: (1,1), (2,1), (1,2), (2,2) as tuples
            expected = [
                (1.0, 1.0),
                (2.0, 1.0),
                (1.0, 2.0),
                (2.0, 2.0)
            ]
            assert drill_points == expected

    def test_expand_circular_cuts(self, app):
        """Test expanding circular cuts."""
        with app.app_context():
            operations = {
                'drill_holes': [],
                'circular_cuts': [
                    {'id': 'c1', 'type': 'single', 'center_x': 5.0, 'center_y': 5.0, 'diameter': 1.0}
                ],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            _, circles, _, _ = GCodeService.expand_operations(operations)

            assert len(circles) == 1
            assert circles[0]['center_x'] == 5.0
            assert circles[0]['center_y'] == 5.0
            assert circles[0]['diameter'] == 1.0

    def test_expand_circular_linear_pattern(self, app):
        """Test expanding circular cuts with linear pattern."""
        with app.app_context():
            operations = {
                'drill_holes': [],
                'circular_cuts': [
                    {'id': 'cp1', 'type': 'pattern_linear', 'start_center_x': 2.0, 'start_center_y': 5.0,
                     'diameter': 0.5, 'axis': 'x', 'spacing': 2.0, 'count': 3}
                ],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            _, circles, _, _ = GCodeService.expand_operations(operations)

            assert len(circles) == 3
            assert circles[0]['center_x'] == 2.0
            assert circles[1]['center_x'] == 4.0
            assert circles[2]['center_x'] == 6.0
            assert all(c['diameter'] == 0.5 for c in circles)

    def test_expand_hexagonal_cuts(self, app):
        """Test expanding hexagonal cuts."""
        with app.app_context():
            operations = {
                'drill_holes': [],
                'circular_cuts': [],
                'hexagonal_cuts': [
                    {'id': 'h1', 'type': 'single', 'center_x': 5.0, 'center_y': 5.0, 'flat_to_flat': 0.5}
                ],
                'line_cuts': []
            }

            _, _, hexes, _ = GCodeService.expand_operations(operations)

            assert len(hexes) == 1
            assert hexes[0]['center_x'] == 5.0
            assert hexes[0]['flat_to_flat'] == 0.5

    def test_expand_line_cuts_passthrough(self, app):
        """Test that line cuts are passed through without expansion."""
        with app.app_context():
            operations = {
                'drill_holes': [],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': [
                    {'id': 'l1', 'points': [
                        {'x': 0, 'y': 0, 'line_type': 'start'},
                        {'x': 1, 'y': 0, 'line_type': 'straight'},
                        {'x': 1, 'y': 1, 'line_type': 'straight'},
                        {'x': 0, 'y': 0, 'line_type': 'straight'}
                    ]}
                ]
            }

            _, _, _, lines = GCodeService.expand_operations(operations)

            assert len(lines) == 1
            assert len(lines[0]['points']) == 4

    def test_expand_empty_operations(self, app):
        """Test expanding empty operations."""
        with app.app_context():
            operations = {
                'drill_holes': [],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }

            drill_points, circles, hexes, lines = GCodeService.expand_operations(operations)

            assert drill_points == []
            assert circles == []
            assert hexes == []
            assert lines == []


class TestValidate:
    """Tests for validate method."""

    def test_validate_valid_drill_job(self, app, sample_job, machine_settings):
        """Test validation of a valid drill job."""
        assert GCodeService.validate(sample_job) == []

    def test_validate_missing_material(self, app, add_part, add_job, sample_tool, machine_settings):
        """Test validation catches missing material."""
        job = add_job(add_part('No Material Part'), 'Drill', 'drill', sample_tool,
                      [f.drill(f.single(1.0, 1.0))])

        assert 'No material selected' in GCodeService.validate(job)

    def test_validate_missing_drill_tool(self, app, sample_part, add_job, machine_settings):
        """Test validation catches missing drill tool for drill job."""
        job = add_job(sample_part, 'Drill', 'drill', None, [f.drill(f.single(1.0, 1.0))])

        assert 'No drill tool selected' in GCodeService.validate(job)

    def test_validate_missing_end_mill_tool(self, app, sample_part, add_job, machine_settings):
        """Test validation catches missing end mill for cut job."""
        job = add_job(sample_part, 'Cut', 'cut', None, [f.circle(1.0, f.single(5.0, 5.0))])

        assert 'No end mill tool selected' in GCodeService.validate(job)

    def test_validate_no_operations(self, app, sample_part, add_job, sample_tool, machine_settings):
        """Test validation catches empty operations."""
        job = add_job(sample_part, 'Drill', 'drill', sample_tool, [])

        assert 'Job has no operations' in GCodeService.validate(job)

    def test_validate_operation_without_points(
            self, app, sample_part, add_job, sample_tool, machine_settings):
        """An operation with no points gives the engine nothing to do."""
        job = add_job(sample_part, 'Drill', 'drill', sample_tool, [f.drill()])

        assert 'Job has no operations' in GCodeService.validate(job)

    def test_validate_out_of_bounds_drill(self, app, sample_part, add_job, sample_tool, machine_settings):
        """Test validation catches out-of-bounds drill points."""
        job = add_job(sample_part, 'Drill', 'drill', sample_tool,
                      [f.drill(f.single(20.0, 5.0))])  # x > max_x (15)

        assert any('exceeds machine bounds' in e for e in GCodeService.validate(job))

    def test_validate_ramp_that_starts_outside_the_machine(
            self, app, sample_part, add_job, sample_end_mill, machine_settings):
        """A ramp comes down from beside the cut, which can be past the machine's travel."""
        def problems(lead_in):
            path = f.line(f.straight(0.1, 5.0), f.straight(4.0, 5.0), lead_in=lead_in)
            job = add_job(sample_part, 'Cut', 'cut', sample_end_mill, [path])
            return [e for e in GCodeService.validate(job) if 'Ramp lead-in' in e]

        # From the left (270) the ramp starts past zero; from the right it lies over the path
        assert len(problems({'type': 'ramp', 'approach_angle': 270})) == 1
        assert problems({'type': 'ramp', 'approach_angle': 90}) == []
        assert problems({'type': 'trace', 'approach_angle': 270}) == []
        assert problems({'type': 'none', 'approach_angle': 270}) == []

    def test_validate_unsaved_operations(self, app, sample_job, machine_settings):
        """Validation checks the operations it is given, not the saved ones."""
        unsaved = f.stored([f.drill(f.single(20.0, 5.0))], 'drill')

        assert any('exceeds machine bounds' in e for e in GCodeService.validate(sample_job, unsaved))
        assert GCodeService.validate(sample_job) == []


class TestGeneratePreviewSVG:
    """Tests for generate_preview_svg method."""

    def test_generate_preview_svg_basic(self, app, sample_job, machine_settings):
        """Test generating SVG preview."""
        svg = GCodeService.generate_preview_svg(sample_job)

        assert svg is not None
        assert svg.startswith('<svg')
        assert '</svg>' in svg
        # Should contain drill point circles
        assert '<circle' in svg

    def test_generate_preview_svg_with_custom_operations(self, app, sample_job, machine_settings):
        """Test generating SVG preview with custom operations."""
        custom_ops = f.stored([f.drill(f.single(7.5, 7.5))], 'drill')
        svg = GCodeService.generate_preview_svg(sample_job, operations=custom_ops)

        assert svg is not None
        assert '<circle' in svg
        assert svg != GCodeService.generate_preview_svg(sample_job)

    def test_generate_preview_svg_with_no_unsaved_operations(self, app, sample_job, machine_settings):
        """An empty unsaved list draws nothing, rather than the saved operations."""
        svg = GCodeService.generate_preview_svg(sample_job, operations=[])

        assert svg != GCodeService.generate_preview_svg(sample_job)

    def test_generate_preview_svg_with_cuts(self, app, sample_cut_job, machine_settings):
        """Test generating SVG preview with circular cuts."""
        svg = GCodeService.generate_preview_svg(sample_cut_job)

        assert svg is not None
        # Should contain circle for the circular cut
        assert '<circle' in svg


class TestGenerate:
    """Tests for generate method (G-code generation)."""

    def test_generate_drill_gcode(self, app, sample_job, machine_settings, general_settings):
        """Test generating drill G-code."""
        result = GCodeService.generate(sample_job)

        assert result is not None
        assert result.main_gcode is not None
        assert 'G90' in result.main_gcode  # Absolute positioning
        assert 'M03' in result.main_gcode  # Spindle on
        assert 'M05' in result.main_gcode  # Spindle off
        assert result.project_name == 'Test_Part_Drill'

    def test_generate_returns_generation_result(self, app, sample_job, machine_settings, general_settings):
        """Test that generate returns a GenerationResult object."""
        result = GCodeService.generate(sample_job)

        # Check GenerationResult structure
        assert hasattr(result, 'main_gcode')
        assert hasattr(result, 'subroutines')
        assert hasattr(result, 'project_name')
        assert hasattr(result, 'warnings')
        assert isinstance(result.subroutines, dict)
        assert isinstance(result.warnings, list)

    def test_generate_raises_on_missing_material(
            self, app, add_part, add_job, sample_tool, machine_settings, general_settings):
        """Test generate raises error for missing material."""
        job = add_job(add_part('No Material'), 'Drill', 'drill', sample_tool,
                      [f.drill(f.single(1.0, 1.0))])

        with pytest.raises(ValueError) as exc_info:
            GCodeService.generate(job)
        assert 'validation failed' in str(exc_info.value).lower()

    def test_generate_gcode_preview(self, app, sample_job, machine_settings, general_settings):
        """Test get_gcode_preview returns proper dict."""
        preview = GCodeService.get_gcode_preview(sample_job)

        assert 'main_gcode' in preview
        assert 'subroutines' in preview
        assert preview['folder_name'] == 'Test_Part_Drill'
        assert 'warnings' in preview
        assert isinstance(preview['subroutines'], dict)


class TestOutputNames:
    """The folder a job's files go in, which is also in every M98 path."""

    def test_output_name_is_part_then_job(self, app, sample_job):
        assert GCodeService.output_name(sample_job) == 'Test_Part_Drill'

    def test_numbered_output_name_starts_with_the_run_order(self, app, sample_part, sample_job,
                                                            add_job, sample_tool):
        second = add_job(sample_part, 'More Holes', 'drill', sample_tool, [])

        assert GCodeService.output_name(sample_job, numbered=True) == '1_Test_Part_Drill'
        assert GCodeService.output_name(second, numbered=True) == '2_Test_Part_More_Holes'

    def test_subroutine_calls_use_the_output_name(
            self, app, sample_part, add_job, sample_tool, machine_settings, general_settings):
        job = add_job(sample_part, 'Row', 'drill', sample_tool,
                      [f.drill(f.linear(1.0, 1.0, 'x+', 0.5, 4))])

        plain = GCodeService.generate(job)
        numbered = GCodeService.generate(job, numbered=True)

        assert 'C:\\Mach3\\GCode\\Test_Part_Row\\' in plain.main_gcode
        assert 'C:\\Mach3\\GCode\\1_Test_Part_Row\\' in numbered.main_gcode


class TestPartDownload:
    """Tests for generate_part_download."""

    def test_one_folder_per_job_in_run_order(
            self, app, sample_part, sample_job, add_job, sample_end_mill,
            machine_settings, general_settings):
        add_job(sample_part, 'Cut', 'cut', sample_end_mill, [f.circle(1.0, f.single(5.0, 5.0))])

        zip_bytes, filename = GCodeService.generate_part_download(sample_part)

        assert filename == 'Test_Part.zip'
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            folders = sorted({name.split('/')[0] for name in zf.namelist()})
        assert folders == ['1_Test_Part_Drill', '2_Test_Part_Cut']

    def test_part_with_no_jobs_is_refused(self, app, sample_part, machine_settings):
        with pytest.raises(ValueError, match='no jobs'):
            GCodeService.generate_part_download(sample_part)

    def test_one_bad_job_refuses_the_whole_part(
            self, app, sample_part, sample_job, add_job, machine_settings, general_settings):
        add_job(sample_part, 'Unfinished', 'cut', None, [])

        with pytest.raises(ValueError, match="Job 'Unfinished'"):
            GCodeService.generate_part_download(sample_part)


class TestConvertedOperations:
    """A project's operations, converted to a job's, generate the G-code they did before."""

    @pytest.mark.parametrize('job_type, legacy', [('drill', LEGACY_DRILL), ('cut', LEGACY_CUT)])
    def test_same_gcode_as_the_engine_gave_for_the_project(
            self, app, sample_part, add_job, sample_tool, sample_end_mill,
            machine_settings, general_settings, job_type, legacy):
        tool = sample_tool if job_type == 'drill' else sample_end_mill
        job = add_job(sample_part, 'Converted', job_type, tool, [])
        job.operations = convert(legacy, job_type)

        # What the engine was given for a project: its stored operations, as they were
        generator = WebGCodeGenerator(
            settings=GCodeService.build_generation_settings(),
            project_name=GCodeService.output_name(job),
            material_depth=GCodeService.get_cut_depth(sample_part.material, job_type == 'drill')
        )
        params = GCodeService.build_tool_params(sample_part.material, tool)
        expected = generator.generate(
            expanded_ops=expand_all_operations(legacy),
            drill_params=params if job_type == 'drill' else None,
            cut_params=params if job_type == 'cut' else None,
            original_operations=legacy
        )

        result = GCodeService.generate_with_params(job, skip_validation=True)

        assert result.main_gcode == expected.main_gcode
        assert result.subroutines == expected.subroutines
        assert result.subroutines, 'the sample should be big enough to use subroutines'


class TestProgramLimits:
    """A job is refused when the program it would be written as goes past what
    the stock or the machine allows (GCodeService.program_issues)."""

    @pytest.fixture
    def job(self, sample_cut_job, machine_settings, general_settings):
        """A 1 inch circle in 1/8 inch sheet: 12000 RPM, 12 inches a minute."""
        return sample_cut_job

    @staticmethod
    def settings(**changes):
        machine = SettingsService.get_machine_settings()
        general = SettingsService.get_general_settings()
        for name, value in changes.items():
            setattr(machine if hasattr(type(machine), name) else general, name, value)
        db.session.commit()

    def test_with_no_limits_set_nothing_is_checked(self, job):
        assert GCodeService.validate(job) == []
        assert GCodeService.program_limits(job).deepest_z is None

    def test_the_placeholders_refuse_nothing_ordinary(self, job):
        self.settings(depth_allowance=0.1, cut_through_buffer=0.01,
                      **SettingsService.MACHINE_PLACEHOLDERS)
        assert GCodeService.validate(job) == []

    def test_deeper_than_the_stock_and_its_allowance(self, job):
        self.settings(depth_allowance=0.1, cut_through_buffer=0.25)
        errors = GCodeService.validate(job)
        assert len(errors) == 1
        # In the part screen's words: no line of G-code, and not how many lines
        assert errors == ['This cut goes 0.375" deep. The stock is 0.125" thick, and 0.1" below '
                          'it is the most allowed']

    def test_a_spindle_speed_the_machine_cannot_run_at(self, job):
        self.settings(spindle_min_rpm=15000.0, spindle_max_rpm=24000.0)
        assert GCodeService.validate(job)[0].startswith(
            'The spindle speed is 12000 RPM. The machine runs from 15000 to 24000')
        assert GCodeService.validate(job)[0].endswith(
            'Change it for this material and tool in Settings > Materials')

    def test_a_feed_above_the_top_speed(self, job):
        # The circle is cut at 9.6: the feed of 12, slowed for the arc
        self.settings(max_feed=9.0)
        assert GCodeService.validate(job)[0].startswith(
            "The feed is 9.6 inches a minute. The machine's top speed is 9")

    def test_taller_than_the_z_travel(self, job):
        self.settings(max_z=0.5)
        assert GCodeService.validate(job) == [
            'The tool rises and falls 0.625" in all. The machine\'s Z travel is 0.5". '
            'Check the heights in Settings > General']

    def test_a_rapid_clearance_is_obeyed_not_refused(self, job):
        self.settings(rapid_clearance=0.05)
        assert GCodeService.validate(job) == []
        gcode = GCodeService.generate(job).main_gcode
        assert 'G00 Z0.0500\nG01 Z0.0000 F2.0' in gcode
        assert 'G00 Z0.0000' not in gcode and 'G00 X0 Y0 Z0' not in gcode

    def test_unsaved_operations_are_checked_too(self, job):
        self.settings(max_z=0.5)
        assert GCodeService.validate(job, []) == ['Job has no operations']

    def test_a_refused_job_is_not_generated(self, job):
        self.settings(max_feed=9.0)
        with pytest.raises(ValueError, match='top speed'):
            GCodeService.generate(job)

    def test_an_arc_that_does_not_close_is_refused_whatever_the_controller(
            self, job, add_job, sample_end_mill):
        """As 17 real jobs had it: the centre is not the same distance from both ends."""
        bent = add_job(job.part, 'Bent', 'cut', sample_end_mill, [f.line(
            f.straight(1.0, 1.0), f.straight(3.0, 1.0), f.arc(4.0, 2.0, 3.0, 2.06))])

        for controller in ('mach3', 'grblhal'):
            self.settings(controller_type=controller)
            errors = GCodeService.validate(bent)
            assert len(errors) == 1, controller
            assert errors[0].startswith("This arc's centre is not the same distance from both "
                                        'its ends (out by 0.0582")')
        assert GCodeService.validate(job) == []

    def test_a_fault_says_which_operation_it_is_in(self, job, add_job, sample_end_mill):
        """As the part screen needs it: the id of the operation, to open its row."""
        mixed = add_job(job.part, 'Mixed', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(2, 2), f.single(4, 2)),
            f.line(f.straight(1.0, 6.0), f.straight(3.0, 6.0), f.arc(4.0, 7.0, 3.0, 7.06)),
            f.line(f.straight(1.0, 10.0), f.straight(3.0, 10.0)),
        ])
        circles, bent, straight = mixed.operations

        issues = GCodeService.validate_issues(mixed)
        # The arc is the path's third point
        assert [(issue['operation_id'], issue['point_id'], issue['about']) for issue in issues] == [
            (bent['id'], bent['points'][2]['id'], 'operation')]
        assert 'not the same distance' in issues[0]['message']

        # Too deep is in every operation: said once for each, not once a circle
        self.settings(depth_allowance=0.1, cut_through_buffer=0.25)
        deep = [issue for issue in GCodeService.validate_issues(mixed)
                if 'deep. The stock is' in issue['message']]
        assert [(issue['operation_id'], issue['point_id']) for issue in deep] == [
            (circles['id'], None), (bent['id'], None), (straight['id'], None)]

    def test_a_fault_with_the_material_or_the_machine_names_no_operation(self, job):
        self.settings(spindle_min_rpm=15000.0, spindle_max_rpm=24000.0, max_feed=9.0, max_z=0.5)
        issues = GCodeService.validate_issues(job)
        assert [(issue['about'], issue['operation_id'], issue['point_id']) for issue in issues] == [
            ('parameters', None, None), ('parameters', None, None), ('settings', None, None)]

    @pytest.mark.parametrize('controller', ['mach3', 'grblhal'])
    @pytest.mark.parametrize('compensation', ['none', 'exterior'])
    def test_a_bad_arc_names_its_point_of_the_path(
            self, controller, compensation, job, add_job, sample_end_mill):
        """Whichever arc it is, cut on the line or beside it, in a row of copies:
        the arc that is wrong is the one named, not the good one before it."""
        self.settings(controller_type=controller)
        path = add_job(job.part, 'Arcs', 'cut', sample_end_mill, [f.line(
            f.straight(1.0, 1.0), f.straight(3.0, 1.0), f.arc(4.0, 2.0, 3.0, 2.0),
            f.straight(4.0, 4.0), f.arc(3.0, 5.0, 3.0, 4.06), f.straight(1.0, 5.0),
            compensation=compensation, pattern={'axis': 'x+', 'spacing': 6, 'count': 2})])
        operation = path.operations[0]

        issues = GCodeService.validate_issues(path)

        assert issues and {(issue['operation_id'], issue['point_id']) for issue in issues} == {
            (operation['id'], operation['points'][4]['id'])}

    def test_the_part_screen_is_told_the_operation(self, job, add_job, sample_end_mill):
        bent = add_job(job.part, 'Bent', 'cut', sample_end_mill, [f.line(
            f.straight(1.0, 1.0), f.straight(3.0, 1.0), f.arc(4.0, 2.0, 3.0, 2.06))])

        checked = {result['name']: result for result in GCodeService.validate_part(job.part.jobs)}
        assert checked['Cut']['issues'] == []
        assert [(issue['severity'], issue['operation_id']) for issue in checked['Bent']['issues']
                ] == [('error', bent.operations[0]['id'])]

    def test_an_arc_a_few_thousandths_out_is_put_right_and_cut(self, job, add_job, sample_end_mill):
        """As 8 real jobs had it: coordinates typed to three places."""
        near = add_job(job.part, 'Near', 'cut', sample_end_mill, [f.line(
            f.straight(1.0, 1.0), f.straight(3.0, 1.0), f.arc(4.0, 2.0, 3.0, 2.004))])

        for controller in ('mach3', 'grblhal'):
            self.settings(controller_type=controller)
            assert GCodeService.validate(near) == [], controller
            assert GCodeService.generate(near).warnings == []


class TestSources:
    """Beside every program is what wrote each of its lines: the operation and
    point (GenerationResult.sources). Never in the program: G-code has no comments."""

    # Each way a program is written: the controller, and whether it has subroutines
    WAYS = [('mach3', True), ('mach3', False), ('grblhal', True)]
    LEAD_INS = ['trace', 'ramp', 'none']

    @staticmethod
    def shop(controller, subroutines, lead_in='trace'):
        machine = SettingsService.get_machine_settings()
        general = SettingsService.get_general_settings()
        machine.controller_type, machine.supports_subroutines = controller, subroutines
        general.circle_lead_in_type = general.hexagon_lead_in_type = lead_in
        general.line_lead_in_type = lead_in
        db.session.commit()

    @staticmethod
    def cuts(job):
        """Where each source cuts: the end of every cutting move the program
        makes, by the source of the line it is on."""
        result = GCodeService.generate(job)
        assert len(result.sources) == len(result.main_gcode.split('\n'))
        path = read_program(result.main_gcode, result.dialect, result.subroutines)
        found = {}
        for move in path.moves:
            if move.kind in (FEED, ARC):
                found.setdefault(result.source_at(move.line), []).append(
                    (round(move.end[0], 4), round(move.end[1], 4)))
        return result, found

    @pytest.mark.parametrize('controller, subroutines', WAYS)
    @pytest.mark.parametrize('lead_in', LEAD_INS)
    def test_every_cut_is_on_lines_that_name_it(
            self, controller, subroutines, lead_in, sample_cut_job, add_job, sample_end_mill,
            machine_settings, general_settings):
        """Circles, a hexagon and a row of paths, far apart: the moves on the
        lines of each are where that cut is, and nowhere else."""
        self.shop(controller, subroutines, lead_in)
        job = add_job(sample_cut_job.part, 'Mixed', 'cut', sample_end_mill, [
            f.circle(1.0, f.single(2, 2), f.linear(6, 2, 'x+', 4, 2)),
            f.hexagon(1.0, f.single(2, 6)),
            f.line(f.straight(5, 10), f.straight(6, 10), f.arc(7, 11, 6, 11),
                   pattern={'axis': 'x+', 'spacing': 4, 'count': 2}),
        ])
        circle, hexagon, line = job.operations
        one, row = circle['points']

        result, found = self.cuts(job)

        def near(source, *centres):
            """Every cutting move of a source ends by one of its centres (the
            cuts are 4 inches apart; a ramp starts a little way off its cut)."""
            return all(any(abs(x - cx) < 2 and abs(y - cy) < 2 for cx, cy in centres)
                       for x, y in found[source])

        assert set(found) == {
            Source(circle['id'], one['id']), Source(circle['id'], row['id']),
            Source(hexagon['id'], hexagon['points'][0]['id']), Source(line['id'])}
        assert near(Source(circle['id'], one['id']), (2, 2))
        assert near(Source(circle['id'], row['id']), (6, 2), (10, 2))
        assert near(Source(hexagon['id'], hexagon['points'][0]['id']), (2, 6))
        assert near(Source(line['id']), (6, 10.5), (10, 10.5))
        # A row is cut at both its places
        assert {x > 8 for x, _ in found[Source(circle['id'], row['id'])]} == {True, False}
        assert {x > 8 for x, _ in found[Source(line['id'])]} == {True, False}

    @pytest.mark.parametrize('controller, subroutines', WAYS)
    def test_every_hole_is_on_lines_that_name_its_point(
            self, controller, subroutines, sample_job, add_job, sample_tool,
            machine_settings, general_settings):
        self.shop(controller, subroutines)
        job = add_job(sample_job.part, 'Holes', 'drill', sample_tool, [
            f.drill(f.single(1, 1), f.linear(2, 1, 'x+', 1, 3)),
            f.drill(f.grid(1, 5, 1, 2, 2, 2)),
        ])
        first, second = job.operations

        _, found = self.cuts(job)

        assert {source: set(places) for source, places in found.items()} == {
            Source(first['id'], first['points'][0]['id']): {(1, 1)},
            Source(first['id'], first['points'][1]['id']): {(2, 1), (3, 1), (4, 1)},
            Source(second['id'], second['points'][0]['id']): {(1, 5), (2, 5), (1, 7), (2, 7)},
        }

    def test_the_header_and_footer_belong_to_no_operation(
            self, sample_cut_job, machine_settings, general_settings):
        result, found = self.cuts(sample_cut_job)
        lines = result.main_gcode.split('\n')
        circle = sample_cut_job.operations[0]

        assert result.sources[0] is None and result.sources[-1] is None
        named = [index for index, source in enumerate(result.sources) if source]
        # The circle's lines are one run, from its first rapid to its lift out
        assert named == list(range(named[0], named[-1] + 1))
        assert set(result.sources) == {None, Source(circle['id'], circle['points'][0]['id'])}
        assert lines[named[0]].startswith('G00 X') and lines[named[-1]] == 'G00 Z0.5000'
        assert not any('M03' in lines[index] or 'M30' in lines[index] for index in named)
        assert result.source_at(0) is None and result.source_at(len(lines) + 1) is None

    @pytest.mark.parametrize('controller, subroutines', WAYS)
    def test_a_hole_left_out_of_a_tube_takes_no_lines(
            self, controller, subroutines, sample_tube_job, machine_settings, general_settings):
        """What is skipped over the hollow of a tube is not drilled, however the
        program is written, and does not put the rest out of step."""
        self.shop(controller, subroutines)
        sample_tube_job.operations = f.stored([f.drill(
            f.single(0.0625, 0.5), f.single(1.0, 0.5), f.single(1.9375, 0.5),
            # A row across the tube: its ends are in the walls, its middle over the hollow
            f.linear(0.0625, 0.75, 'x+', 0.625, 4),
            # A row along a wall: all of it is drilled
            f.linear(0.0625, 0.125, 'y+', 0.125, 3))], 'drill')
        db.session.commit()
        points = sample_tube_job.operations[0]['points']
        kept = GCodeService.prepare_operations(sample_tube_job)['drill_points']
        assert kept == [(0.0625, 0.5), (1.9375, 0.5), (0.0625, 0.75), (1.9375, 0.75),
                        (0.0625, 0.125), (0.0625, 0.25), (0.0625, 0.375)]

        _, found = self.cuts(sample_tube_job)

        operation_id = sample_tube_job.operations[0]['id']
        assert {source: set(places) for source, places in found.items()} == {
            Source(operation_id, points[0]['id']): {(0.0625, 0.5)},
            Source(operation_id, points[2]['id']): {(1.9375, 0.5)},
            Source(operation_id, points[3]['id']): {(0.0625, 0.75), (1.9375, 0.75)},
            Source(operation_id, points[4]['id']): {(0.0625, 0.125), (0.0625, 0.25), (0.0625, 0.375)},
        }

    def test_operations_with_no_ids_have_no_sources(self, sample_cut_job, general_settings,
                                                    machine_settings):
        """The engine given cuts that say nothing of where they come from (as
        before parts and jobs) writes the same program, with nothing named."""
        named = GCodeService.generate(sample_cut_job)
        generator = WebGCodeGenerator(
            GCodeService.build_generation_settings(), named.project_name,
            GCodeService.get_cut_depth(sample_cut_job.part.material, is_drill=False))
        bare = generator.generate(
            expanded_ops=expand_all_operations({'circular_cuts': [
                {'type': 'single', 'center_x': 5.0, 'center_y': 5.0, 'diameter': 1.0}]}),
            cut_params=GCodeService.build_tool_params(
                sample_cut_job.part.material, sample_cut_job.tool, 'end_mill_1flute'))

        assert bare.main_gcode == named.main_gcode
        assert bare.sources == [None] * len(named.sources)
