"""Tests for GCodeService."""
import io
import zipfile

import pytest

from src.gcode_generator import WebGCodeGenerator
from src.pattern_expander import expand_all_operations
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
        assert 'Z goes to -0.3750, deeper than the stock and its allowance (-0.2250)' in errors[0]

    def test_a_spindle_speed_the_machine_cannot_run_at(self, job):
        self.settings(spindle_min_rpm=15000.0, spindle_max_rpm=24000.0)
        assert "Spindle speed 12000 is outside the machine's range" in GCodeService.validate(job)[0]

    def test_a_feed_above_the_top_speed(self, job):
        # The circle is cut at 9.6: the feed of 12, slowed for the arc
        self.settings(max_feed=9.0)
        assert "Feed 9.6 is above the machine's top speed" in GCodeService.validate(job)[0]

    def test_taller_than_the_z_travel(self, job):
        self.settings(max_z=0.5)
        assert "more than the machine's Z travel (0.5)" in GCodeService.validate(job)[0]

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
            assert 'An arc ends 0.0582 inches off its circle' in errors[0]
        assert GCodeService.validate(job) == []

    def test_an_arc_a_few_thousandths_out_is_put_right_and_cut(self, job, add_job, sample_end_mill):
        """As 8 real jobs had it: coordinates typed to three places."""
        near = add_job(job.part, 'Near', 'cut', sample_end_mill, [f.line(
            f.straight(1.0, 1.0), f.straight(3.0, 1.0), f.arc(4.0, 2.0, 3.0, 2.004))])

        for controller in ('mach3', 'grblhal'):
            self.settings(controller_type=controller)
            assert GCodeService.validate(near) == [], controller
            assert GCodeService.generate(near).warnings == []
