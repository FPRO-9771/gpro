"""G-code generation service."""
from typing import Dict, List, Optional, Tuple
import math
import os

from web.models import Job, Material, Part, Tool
from web.services.operation_service import OperationService
from web.services.settings_service import SettingsService

from src.gcode_generator import (
    WebGCodeGenerator,
    GenerationSettings,
    ToolParams,
    GenerationResult
)
from src.pattern_expander import expand_all_operations
from src.tube_void_checker import filter_operations_for_tube
from src.constants import (
    CUTTING_PARAMS, JOB_TYPE_DRILL, MATERIAL_FORM_TUBE, TOOL_TYPE_DRILL, TOOL_TYPE_INFO,
    dialect_for_controller
)
from src.utils.multipass import get_material_depth, get_stored_material_depth
from src.utils.gcode_format import sanitize_project_name
from src.models import Source
from src.utils.gcode_reader import ProgramIssue, read_program
from src.utils.arc_utils import close_path_arcs
from src.utils.program_checks import (
    ABOUT_MACHINE, ABOUT_PARAMETERS, ABOUT_PROGRAM, ABOUT_SETTINGS,
    ProgramLimits, arc_closes, arc_end_off, check_program
)
from src.utils.file_manager import (
    create_output_directory,
    write_main_file,
    write_subroutine_file,
    package_directories
)
from src.utils.config_writer import write_config_file
from src.utils.tool_compensation import compensate_line_path
from src.utils.validators import validate_stepdown, validate_feed_rates
from web.services.preview_service import Colors as PreviewColors, PreviewService


class GCodeService:
    """Service for G-code generation and validation."""

    @staticmethod
    def get_cut_depth(material: Material, is_drill: bool,
                      tip_compensation: Optional[float] = None) -> float:
        """
        Get the total Z depth a tool is driven to in a material.

        Drills go the material depth plus the drill's tip compensation. End
        mills go the material depth plus the cut-through buffer, to ensure
        complete separation. Pass and peck counts are worked out from this.
        """
        depth = get_material_depth(material)
        if is_drill:
            return depth + (tip_compensation or 0.0)
        return depth + (SettingsService.get_general_settings().cut_through_buffer or 0.0)

    @staticmethod
    def get_cutting_params_table() -> Dict:
        """
        Get every material's cutting parameters, with what is needed to lay
        them out as one table: the columns and tools of each tool type, and
        the depth each tool is driven to in each material.

        Two tools of the same type and size share one set of parameters, so
        only the first is listed.
        """
        tools_by_type = {}
        for tool_type in TOOL_TYPE_INFO:
            by_size = {}
            for tool in SettingsService.get_tools_by_type(tool_type):
                by_size.setdefault(SettingsService.tool_size_key(tool.size), tool)
            tools_by_type[tool_type] = by_size

        return {
            'tool_types': [
                {
                    'key': tool_type,
                    'label': info['label'],
                    'step': info['step'],
                    'depth_param': info['depth_param'],
                    'params': [{'name': name, **CUTTING_PARAMS[name]} for name in info['params']],
                    'tools': [
                        {'size': size_key, 'description': tool.description or ''}
                        for size_key, tool in tools_by_type[tool_type].items()
                    ],
                }
                for tool_type, info in TOOL_TYPE_INFO.items()
            ],
            'materials': [
                {
                    'id': material.id,
                    'display_name': material.display_name,
                    'base_material': material.base_material,
                    'form': material.form,
                    'depth_known': get_stored_material_depth(material) is not None,
                    'cut_depths': {
                        tool_type: {
                            size_key: GCodeService.get_cut_depth(
                                material,
                                is_drill=tool_type == TOOL_TYPE_DRILL,
                                tip_compensation=tool.tip_compensation
                            )
                            for size_key, tool in tools.items()
                        }
                        for tool_type, tools in tools_by_type.items()
                    },
                    'gcode_standards': material.gcode_standards or {},
                }
                for material in SettingsService.get_all_materials()
            ],
        }

    @staticmethod
    def get_gcode_params(material: Material, tool_size: float, tool_type: str) -> Optional[Dict]:
        """
        Get G-code parameters for a material/tool combination.

        Returns dict with spindle_speed, feed_rate, plunge_rate, and
        pecking_depth (drill) or pass_depth (end mills).
        """
        if not material or not material.gcode_standards:
            return None

        size_key = SettingsService.tool_size_key(tool_size)
        tool_standards = material.gcode_standards.get(tool_type, {})
        params = tool_standards.get(size_key)

        if not params:
            return None

        # Get material depth
        material_depth = get_material_depth(material)

        return {
            'spindle_speed': params.get('spindle_speed'),
            'feed_rate': params.get('feed_rate'),
            'plunge_rate': params.get('plunge_rate'),
            'pecking_depth': params.get('pecking_depth'),
            'pass_depth': params.get('pass_depth'),
            'material_depth': material_depth
        }

    @staticmethod
    def expand_operations(operations: Dict) -> Tuple[List, List, List, List]:
        """
        Expand all pattern types to individual coordinates.

        Returns: (drill_points, circular_cuts, hexagonal_cuts, line_cuts)
        """
        expanded = expand_all_operations(operations)
        return (
            expanded['drill_points'],
            expanded['circular_cuts'],
            expanded['hexagonal_cuts'],
            expanded['line_cuts']
        )

    @staticmethod
    def engine_operations(job: Job, operations: Optional[List[Dict]] = None) -> Dict:
        """
        A job's operations as the four lists the G-code engine takes.

        Args:
            operations: Operations to use instead of the saved ones (unsaved changes)
        """
        return OperationService.to_engine(
            operations if operations is not None else job.operations)

    @staticmethod
    def operation_shapes(operation: Dict) -> List[Tuple[Optional[str], object]]:
        """
        What the engine cuts for one operation, each with the id of the point
        it comes from: (point id, shape) pairs in cutting order.

        A shape is an expanded item from src/pattern_expander.py: an (x, y)
        tuple for a hole, a dict for a circle, hexagon or path. A point that
        is a row or grid gives several shapes with its id. A path is one
        shape (or copies of it) made from all the points, so its id is None.
        """
        def shapes(operation: Dict) -> List:
            expanded = expand_all_operations(OperationService.to_engine([operation]))
            return next((items for items in expanded.values() if items), [])

        if operation['type'] == 'line':
            return [(None, shape) for shape in shapes(operation)]
        return [
            (point.get('id'), shape)
            for point in operation['points']
            for shape in shapes({**operation, 'points': [point]})
        ]

    @staticmethod
    def validate(job: Job, operations: Optional[List[Dict]] = None) -> List[str]:
        """
        Validate a job before generating G-code.

        Args:
            operations: Operations to check instead of the saved ones (unsaved changes)

        Returns list of error messages (empty if valid).
        """
        return [issue['message'] for issue in GCodeService.validate_issues(job, operations)]

    @staticmethod
    def validate_issues(job: Job, operations: Optional[List[Dict]] = None) -> List[Dict]:
        """
        What stops a job from being generated, and where each problem is.

        Args:
            operations: Operations to check instead of the saved ones (unsaved changes)

        Returns:
            A dict per problem: 'message', and the 'operation_id' and
            'point_id' it is about (None for a problem with the job as a
            whole; 'point_id' is also None for a problem with a path, unless
            it is with one arc of it). For a fault from the checks before a
            cut, 'about' is what kind of thing it is about
            (program_checks.Check.about); else None
        """
        issues = []

        def problem(message: str, operation: Optional[Dict] = None,
                    point_id: Optional[str] = None) -> None:
            issues.append({
                'message': message,
                'operation_id': operation.get('id') if operation else None,
                'point_id': point_id,
                'about': None,
            })

        machine = SettingsService.get_machine_settings()
        general = SettingsService.get_general_settings()
        is_drill = job.job_type == JOB_TYPE_DRILL
        material = job.part.material
        tool = job.tool

        # Check required fields
        if not material:
            problem("No material selected")
        if not tool:
            problem("No drill tool selected" if is_drill else "No end mill tool selected")

        # Validate stepdown for cutting operations (blocking errors)
        if not is_drill and tool and material:
            params = GCodeService.get_gcode_params(material, tool.size, tool.tool_type)
            if params and params.get('pass_depth'):
                stepdown_errors, _ = validate_stepdown(
                    params['pass_depth'], tool.size, general.max_stepdown_factor or 0.5)
                for message in stepdown_errors:
                    problem(message)

        # Check operations exist
        if operations is None:
            operations = job.operations or []
        if not any(operation['points'] for operation in operations):
            problem("Job has no operations")

        # Validate coordinates are within machine bounds
        max_x = machine.max_x
        max_y = machine.max_y
        allow_negative = general.allow_negative_coordinates

        def check_extent(label: str, operation: Dict, point_id: Optional[str],
                         x: float, y: float, reach_x: float, reach_y: float) -> None:
            """Check a shape centred on x, y that reaches reach_x and reach_y from it."""
            if x + reach_x > max_x or y + reach_y > max_y:
                problem(f"{label} at ({x}, {y}) extends outside machine bounds", operation, point_id)
            elif not allow_negative and (x - reach_x < 0 or y - reach_y < 0):
                problem(f"{label} at ({x}, {y}) extends past zero", operation, point_id)

        thickness = get_material_depth(material) if material else None
        lead_in = GCodeService._lead_in_planner(job)

        for operation in operations:
            kind = operation['type']
            # A cut with its own depth stops part-way: it can't go deeper than the material
            depth = operation.get('depth')
            if depth and thickness is not None and depth > thickness + 1e-9:
                problem(f'Depth {depth:g}" is deeper than the material is thick ({thickness:g}")',
                        operation)
            for point_id, shape in GCodeService.operation_shapes(operation):
                # A ramp comes down from beside the cut: that point must be reachable too
                entry = lead_in(kind, shape) if kind != 'drill' else None
                if entry and entry['type'] == 'ramp':
                    x, y = entry['start']
                    if x > max_x or y > max_y or (not allow_negative and (x < 0 or y < 0)):
                        problem(f"Ramp lead-in starts at ({x:.3f}, {y:.3f}), outside machine bounds. "
                                "Use the Trace lead-in, or change the ramp's approach angle",
                                operation, point_id)
                if kind == 'drill':
                    x, y = shape
                    if x > max_x or y > max_y:
                        problem(f"Drill point ({x}, {y}) exceeds machine bounds", operation, point_id)
                    elif not allow_negative and (x < 0 or y < 0):
                        problem(f"Drill point ({x}, {y}) is outside machine bounds "
                                "(negative coordinate)", operation, point_id)
                elif kind == 'circle':
                    radius = shape['diameter'] / 2
                    check_extent('Circle', operation, point_id,
                                 shape['center_x'], shape['center_y'], radius, radius)
                elif kind == 'hexagon':
                    # Hex extends apothem in X, circumradius in Y (point-up orientation)
                    check_extent('Hexagon', operation, point_id,
                                 shape['center_x'], shape['center_y'],
                                 shape['flat_to_flat'] / 2, shape['flat_to_flat'] / math.sqrt(3))
                else:
                    compensation = shape.get('compensation', 'none')
                    points_to_check = shape.get('points', [])

                    # Apply compensation for validation if applicable
                    if compensation != 'none' and tool:
                        try:
                            points_to_check = compensate_line_path(
                                points_to_check, tool.size, compensation)
                        except ValueError as e:
                            problem(str(e), operation)
                            continue

                    for p in points_to_check:
                        if p['x'] > max_x or p['y'] > max_y:
                            problem(f"Line point ({p['x']:.3f}, {p['y']:.3f}) exceeds machine bounds",
                                    operation)
                        elif not allow_negative and (p['x'] < 0 or p['y'] < 0):
                            problem(f"Line point ({p['x']:.3f}, {p['y']:.3f}) has negative coordinate",
                                    operation)

        # With nothing else wrong the program can be written: check what it would do
        if not issues:
            by_id = {operation['id']: operation for operation in operations}
            for issue in GCodeService.program_issues(job, operations):
                operation = by_id.get(issue.source.operation_id) if issue.source else None
                where = GCodeService.WHERE_TO_PUT_RIGHT.get(issue.about)
                issues.append({
                    'message': f"{issue.message}. {where}" if where else issue.message,
                    'operation_id': operation['id'] if operation else None,
                    'point_id': GCodeService._arc_point(operation, issue),
                    'about': issue.about,
                })

        return issues

    # Where on the site a fault from the checks before a cut is put right, by
    # what its check is about (program_checks.Check.about). Said after the
    # check's own message. A fault about an operation opens that operation
    WHERE_TO_PUT_RIGHT = {
        ABOUT_PARAMETERS: "Change it for this material and tool in Settings > Materials",
        ABOUT_SETTINGS: "Check the heights in Settings > General",
        ABOUT_MACHINE: "Check Settings > Machine",
        ABOUT_PROGRAM: "This should not happen: tell a mentor",
    }

    @staticmethod
    def _arc_point(operation: Optional[Dict], issue: ProgramIssue) -> Optional[str]:
        """
        The id of the point of a path that a fault with an arc is at: the arc
        that does not close whose end is nearest to where the fault is. (The
        program's arc is not the drawn one: compensation moves it, and it may
        be a copy in a row.)

        Args:
            operation: The operation the fault is in, if it is in one
            issue: The fault

        Returns:
            The point's id, or None if the fault is not at an arc of a path
        """
        if not operation or operation['type'] != 'line' or issue.place is None:
            return None
        arcs = []
        for _, shape in GCodeService.operation_shapes(operation):
            path = close_path_arcs(shape['points'])  # As the engine cuts it
            for index, point in enumerate(path):
                if index == 0 or point.get('line_type') != 'arc':
                    continue
                start = (path[index - 1]['x'], path[index - 1]['y'])
                end = (point['x'], point['y'])
                centre = (point.get('arc_center_x', end[0]), point.get('arc_center_y', end[1]))
                closes = arc_closes(arc_end_off(start, end, centre), math.dist(start, centre))
                arcs.append((closes, math.dist(end, issue.place), operation['points'][index]['id']))
        return min(arcs)[2] if arcs else None

    @staticmethod
    def program_limits(job: Job) -> ProgramLimits:
        """
        The numbers the checks before a cut hold a job's program to, as far
        as the site knows them: from its stock and the settings. A setting
        that is not set is not checked; where the stock is on the table is
        known only to the machine.
        """
        machine = SettingsService.get_machine_settings()
        general = SettingsService.get_general_settings()
        material = job.part.material
        thickness = get_stored_material_depth(material) if material else None

        deepest = None
        if thickness is not None and general.depth_allowance is not None:
            deepest = -(thickness + general.depth_allowance)
        spindle_range = None
        if machine.spindle_max_rpm is not None:
            spindle_range = (machine.spindle_min_rpm or 0.0, machine.spindle_max_rpm)
        return ProgramLimits(
            deepest_z=deepest,
            stock_thickness=thickness,
            rapid_floor=general.rapid_clearance or 0.0,
            spindle_range=spindle_range,
            max_feed=machine.max_feed,
            max_height=machine.max_z,
        )

    @staticmethod
    def program_issues(job: Job, operations: Optional[List[Dict]] = None) -> List[ProgramIssue]:
        """
        What is wrong with the program a job would be written as: it is
        generated, read back, and put through every check in
        src/utils/program_checks.py, the one list of checks before a cut. The
        agent runs the same list when the cut starts (machine/precut.py).

        Call only for a job that is otherwise valid.

        Args:
            operations: Operations to check instead of the saved ones (unsaved changes)

        Returns:
            The faults (empty if the program is within its limits). Each has
            the `source` of the line it is on: the operation that wrote it
            (src.models.Source), or None for a fault that is not about one
            operation. A fault in several operations is there once for each
        """
        general = SettingsService.get_general_settings()
        if general.safety_height is None or general.travel_height is None:
            return []  # The shop's heights are not set: no program can be written yet
        try:
            result = GCodeService.generate_with_params(
                job, skip_validation=True, operations=operations)
        except ValueError:
            return []  # No cutting parameters: validation says so elsewhere
        # The checks say a fault once for each source. Named by operation
        # alone, a fault in every hole of an operation is said once, not
        # once a hole
        sources = [Source(source.operation_id) if source else None for source in result.sources]
        path = read_program(result.main_gcode, result.dialect, result.subroutines, sources=sources)
        return check_program(path, GCodeService.program_limits(job))

    @staticmethod
    def get_validation_warnings(job: Job, operations: Optional[List[Dict]] = None) -> List[str]:
        """
        Get non-blocking warnings for a job.

        These warnings don't prevent generation but inform the user
        of potential issues or risky configurations.

        Args:
            operations: Operations to check instead of the saved ones (unsaved changes)

        Returns list of warning messages.
        """
        warnings = []
        general = SettingsService.get_general_settings()
        is_drill = job.job_type == JOB_TYPE_DRILL

        # Get tool and material for parameter checks
        if not is_drill:
            end_mill = job.tool
            material = job.part.material

            if end_mill and material:
                params = GCodeService.get_gcode_params(material, end_mill.size, end_mill.tool_type)
                if params:
                    # Stepdown warnings (non-blocking)
                    if params.get('pass_depth'):
                        _, stepdown_warnings = validate_stepdown(
                            params['pass_depth'],
                            end_mill.size,
                            general.max_stepdown_factor or 0.5
                        )
                        warnings.extend(stepdown_warnings)

                    # Feed rate warnings
                    if params.get('feed_rate') and params.get('plunge_rate'):
                        feed_warnings = validate_feed_rates(
                            params['feed_rate'],
                            params['plunge_rate']
                        )
                        warnings.extend(feed_warnings)

        # Warn if lead-in is disabled for profile cuts (cut jobs)
        if not is_drill:
            engine_ops = GCodeService.engine_operations(job, operations)
            disabled_lead_ins = []

            if engine_ops['circular_cuts'] and (general.circle_lead_in_type or 'trace') == 'none':
                disabled_lead_ins.append('circle')
            if engine_ops['hexagonal_cuts'] and (general.hexagon_lead_in_type or 'trace') == 'none':
                disabled_lead_ins.append('hexagon')
            if engine_ops['line_cuts'] and (general.line_lead_in_type or 'trace') == 'none':
                disabled_lead_ins.append('line')

            if disabled_lead_ins:
                cut_types = ', '.join(disabled_lead_ins)
                warnings.append(
                    f"Lead-in is disabled for {cut_types} cuts. "
                    "This increases risk of end mill breakage from vertical plunge. "
                    "Consider enabling 'Trace' or 'Ramp' lead-in in General Settings."
                )

        return warnings

    @staticmethod
    def generate_preview_svg(
        job: Job,
        operations: Optional[List[Dict]] = None,
        coords_mode: str = 'off'
    ) -> str:
        """
        Generate an SVG preview of one job's toolpaths.

        Args:
            job: The job to preview
            operations: Operations to draw instead of the saved ones (unsaved changes)
            coords_mode: 'off', 'feature' (show feature coords), or 'toolpath' (show compensated coords)
        """
        face = GCodeService._job_face(job)
        return PreviewService.generate_svg(
            [GCodeService._preview_job(job, 0, operations)],
            *GCodeService._preview_outline(job.part, face),
            coords_mode=coords_mode
        )

    @staticmethod
    def generate_part_preview(
        part: Part,
        jobs: List,
        coords_mode: str = 'off',
        face: Optional[str] = None
    ) -> Dict:
        """
        Generate one SVG preview of all of a part's jobs.

        The jobs of a tube part can be on different faces, which don't share a
        drawing: only the jobs on ``face`` are drawn.

        Args:
            part: The part
            jobs: Its jobs in run order: saved, or drafts of unsaved changes
                (``JobService.drafts``)
            coords_mode: 'off', 'feature' or 'toolpath'
            face: Tube parts only, 'wide' or 'narrow'. Defaults to the first job's face.

        Returns:
            Dict with 'svg', the 'face' drawn (None unless a tube) and 'jobs':
            for each job its 'job_id', 'color', 'face' and whether it was 'drawn'
        """
        faces = [GCodeService._job_face(job) for job in jobs]
        if face is None and faces:
            face = faces[0]

        drawn = []
        legend = []
        for index, (job, job_face) in enumerate(zip(jobs, faces)):
            preview = GCodeService._preview_job(job, index)
            if job_face == face:
                drawn.append(preview)
            legend.append({
                'job_id': job.id, 'color': preview['color'],
                'face': job_face, 'drawn': job_face == face,
            })

        svg = PreviewService.generate_svg(
            drawn, *GCodeService._preview_outline(part, face), coords_mode=coords_mode)
        return {'svg': svg, 'face': face, 'jobs': legend}

    @staticmethod
    def validate_part(jobs: List) -> List[Dict]:
        """
        Check every job of a part before generating G-code.

        Args:
            jobs: The part's jobs in run order: saved, or drafts of unsaved
                changes (``JobService.drafts``)

        Returns:
            For each job a dict with 'job_id', 'name', 'valid', 'errors' and
            'warnings' (messages), and 'issues': every error and warning with
            its 'severity' and the 'operation_id' and 'point_id' it is about
        """
        results = []
        for job in jobs:
            issues = [{'severity': 'error', **issue} for issue in GCodeService.validate_issues(job)]
            warnings = GCodeService.get_validation_warnings(job)
            issues += [
                {'severity': 'warning', 'message': warning, 'operation_id': None, 'point_id': None,
                 'about': None}
                for warning in warnings
            ]
            results.append({
                'job_id': job.id, 'name': job.name,
                'valid': not any(issue['severity'] == 'error' for issue in issues),
                'errors': [issue['message'] for issue in issues if issue['severity'] == 'error'],
                'warnings': warnings,
                'issues': issues,
            })
        return results

    @staticmethod
    def _job_face(job) -> Optional[str]:
        """Which face of a tube a job is cut on: 'wide' or 'narrow'. None for sheet."""
        material = job.part.material
        if not material or material.form != MATERIAL_FORM_TUBE:
            return None
        return job.tube_orientation or 'wide'

    @staticmethod
    def _preview_outline(part: Part, face: Optional[str]) -> Tuple[float, float, Optional[float], bool]:
        """
        What a preview draws the toolpaths on: width, height, tube wall
        thickness, and whether that outline is the part's own stock.

        A tube is drawn laid flat (X is its length, Y is the face that is up).
        A sheet has no size of its own, so the machine bed is drawn.
        """
        material = part.material
        if material and material.form == MATERIAL_FORM_TUBE:
            width = part.working_length or 12.0  # Default 12" if not set
            height = material.outer_height if face == 'narrow' else material.outer_width
            return width, height, material.wall_thickness, True

        machine = SettingsService.get_machine_settings()
        return machine.max_x, machine.max_y, None, False

    @staticmethod
    def _preview_job(job, index: int, operations: Optional[List[Dict]] = None) -> Dict:
        """
        A job as PreviewService draws it: its colour, its tool, and each
        operation's points expanded to the shapes the engine cuts.

        Args:
            index: The job's place in the run order, which sets its colour
            operations: Operations to draw instead of the job's own
        """
        if operations is None:
            operations = job.operations or []

        lead_in = GCodeService._lead_in_planner(job)
        previews = []
        for operation in operations:
            kind = operation['type']
            preview = {
                'id': operation.get('id'), 'type': kind,
                'shapes': [
                    (point_id, shape, lead_in(kind, shape) if kind != 'drill' else None)
                    for point_id, shape in GCodeService.operation_shapes(operation)
                ],
            }
            if kind == 'line':
                # Every copy of a path has the operation's points
                preview['point_ids'] = [point.get('id') for point in operation['points']]
            previews.append(preview)

        return {
            'id': job.id,
            'color': PreviewColors.for_job(index),
            'tool_diameter': job.tool.size if job.tool else None,
            'operations': previews,
        }

    @staticmethod
    def _lead_in_planner(job):
        """
        A function that says how the tool leads in to one of a job's cuts, for
        drawing it: lead_in(shape_type, shape) gives a dict, or None for a
        cut that can't be made. The answer comes from the G-code engine (plan_cut), so the
        drawing is what will be cut.

        The dict has 'type' ('ramp' or 'profile'), 'start' (where the tool
        comes down from) and 'end' (where the profile starts). A 'profile'
        one comes down where the profile starts: a trace, which goes down
        along the cut's own line, and a plunge.

        With no tool, or no cutting parameters for it in the part's material,
        nothing can be generated and no lead-in is drawn.
        """
        params = None
        if job.job_type != JOB_TYPE_DRILL:
            params = GCodeService.build_tool_params(job.part.material, job.tool)
        if not params:
            return lambda shape_type, shape: None

        # Depth plays no part in where a cut starts
        generator = WebGCodeGenerator(GCodeService.build_generation_settings(), job.name, 0)
        generator.set_lead_in_distance(params)

        def lead_in(shape_type: str, shape: Dict) -> Optional[Dict]:
            plan = generator.plan_cut(shape_type, shape, params)
            config = plan.lead_in if plan else None
            if config and config.lead_in_type == 'ramp' and config.lead_in_point:
                return {'type': 'ramp', 'start': config.lead_in_point, 'end': plan.profile_start}
            if plan:
                return {'type': 'profile', 'start': plan.profile_start, 'end': plan.profile_start}
            return None

        return lead_in

    @staticmethod
    def build_generation_settings(dialect: Optional[str] = None) -> GenerationSettings:
        """
        Build GenerationSettings from machine and general settings.

        Args:
            dialect: The G-code dialect to write. Defaults to the one the
                machine's controller takes (Settings > Machine)

        Returns GenerationSettings configured from database settings.
        """
        general = SettingsService.get_general_settings()
        machine = SettingsService.get_machine_settings()

        return GenerationSettings(
            safety_height=general.safety_height,
            travel_height=general.travel_height,
            spindle_warmup_seconds=general.spindle_warmup_seconds,
            supports_subroutines=machine.supports_subroutines,
            supports_canned_cycles=machine.supports_canned_cycles,
            gcode_base_path=machine.gcode_base_path,
            max_x=machine.max_x,
            max_y=machine.max_y,
            circle_lead_in_type=general.circle_lead_in_type or 'trace',
            hexagon_lead_in_type=general.hexagon_lead_in_type or 'trace',
            line_lead_in_type=general.line_lead_in_type or 'trace',
            ramp_angle=general.ramp_angle or 3.0,
            first_pass_feed_factor=general.first_pass_feed_factor or 0.7,
            max_stepdown_factor=general.max_stepdown_factor or 0.5,
            corner_slowdown_enabled=general.corner_slowdown_enabled if general.corner_slowdown_enabled is not None else True,
            corner_feed_factor=general.corner_feed_factor or 0.5,
            arc_slowdown_enabled=general.arc_slowdown_enabled if general.arc_slowdown_enabled is not None else True,
            arc_feed_factor=general.arc_feed_factor or 0.8,
            dialect=dialect or dialect_for_controller(machine.controller_type),
            rapid_clearance=general.rapid_clearance or 0.0
        )

    @staticmethod
    def build_tool_params(
        material: Material,
        tool: Tool,
        tool_type: str = None
    ) -> Optional[ToolParams]:
        """
        Build ToolParams from material and tool.

        Args:
            material: Material to get G-code standards from
            tool: Tool to get parameters for
            tool_type: Override tool type (defaults to tool.tool_type or 'drill')

        Returns ToolParams or None if no parameters found.
        """
        if not tool or not material:
            return None

        effective_tool_type = tool_type or tool.tool_type
        params = GCodeService.get_gcode_params(material, tool.size, effective_tool_type)

        if not params:
            return None

        return ToolParams(
            spindle_speed=params['spindle_speed'],
            feed_rate=params['feed_rate'],
            plunge_rate=params['plunge_rate'],
            pecking_depth=params.get('pecking_depth'),
            pass_depth=params.get('pass_depth'),
            tool_diameter=tool.size
        )

    @staticmethod
    def prepare_operations(job: Job, operations: Optional[List[Dict]] = None) -> Dict:
        """
        Expand and filter operations for a job.

        Args:
            operations: Operations to use instead of the saved ones (unsaved changes)

        Returns expanded operations dict ready for generation.
        """
        material = job.part.material
        drill_tool = job.tool if job.job_type == JOB_TYPE_DRILL else None
        end_mill_tool = job.tool if job.job_type != JOB_TYPE_DRILL else None

        # Expand operations
        expanded = expand_all_operations(GCodeService.engine_operations(job, operations))

        # Filter for tube void if applicable
        if material and material.form == 'tube' and job.tube_void_skip:
            drill_diameter = drill_tool.size if drill_tool else None
            end_mill_diameter = end_mill_tool.size if end_mill_tool else None

            expanded = filter_operations_for_tube(
                expanded, material, drill_diameter, end_mill_diameter
            )

        return expanded

    @staticmethod
    def output_name(job: Job, numbered: bool = False) -> str:
        """
        The name of the folder a job's G-code files go in, which is also in
        the path of every M98 subroutine call: "<part>_<job>".

        Args:
            numbered: Put the job's place in the run order first
                ("1_<part>_<job>"), for a download of every job of a part
        """
        name = f"{job.part.name}_{job.name}"
        if numbered:
            name = f"{job.position + 1}_{name}"
        return sanitize_project_name(name)

    @staticmethod
    def generate_with_params(
        job: Job,
        cut_params: Optional[ToolParams] = None,
        drill_params: Optional[ToolParams] = None,
        output_name_suffix: str = '',
        skip_validation: bool = False,
        numbered: bool = False,
        dialect: Optional[str] = None,
        operations: Optional[List[Dict]] = None
    ) -> GenerationResult:
        """
        Generate G-code for a job with custom tool parameters.

        This method allows overriding the tool parameters that would normally
        be derived from the material's gcode_standards. Useful for testing
        different cutting parameters.

        Args:
            job: Job to generate G-code for
            cut_params: Custom cutting parameters (overrides material standards)
            drill_params: Custom drilling parameters (overrides material standards)
            output_name_suffix: Suffix to append to the output name (e.g., '_very_safe')
            skip_validation: Skip job validation (useful for parameter testing)
            numbered: Number the output folder by run order (see output_name)
            dialect: The G-code dialect to write (see build_generation_settings)
            operations: Operations to use instead of the saved ones (unsaved changes)

        Returns GenerationResult with main_gcode, subroutines dict, and warnings.
        """
        # Validate first (unless skipped)
        if not skip_validation:
            errors = GCodeService.validate(job)
            if errors:
                raise ValueError(f"Job validation failed: {'; '.join(errors)}")

        # Get material
        material = job.part.material
        if not material:
            raise ValueError("No material selected")

        is_drill = job.job_type == JOB_TYPE_DRILL
        drill_tool = job.tool if is_drill else None
        material_depth = GCodeService.get_cut_depth(
            material,
            is_drill=is_drill,
            tip_compensation=drill_tool.tip_compensation if drill_tool else None
        )

        # Build generation settings
        gen_settings = GCodeService.build_generation_settings(dialect)

        # Use provided params or build from material/tool
        if cut_params is None and not is_drill:
            end_mill_tool = job.tool
            if end_mill_tool:
                cut_params = GCodeService.build_tool_params(
                    material, end_mill_tool, end_mill_tool.tool_type
                )

        if drill_params is None and is_drill:
            if drill_tool:
                drill_params = GCodeService.build_tool_params(
                    material, drill_tool, 'drill'
                )

        # Check we have at least one set of params
        if not drill_params and not cut_params:
            raise ValueError("No G-code parameters provided or found for tool/material")

        # Prepare operations
        expanded = GCodeService.prepare_operations(job, operations)

        # Create generator with optional name suffix
        generator = WebGCodeGenerator(
            settings=gen_settings,
            project_name=GCodeService.output_name(job, numbered) + output_name_suffix,
            material_depth=material_depth
        )

        # Generate G-code
        result = generator.generate(
            expanded_ops=expanded,
            drill_params=drill_params,
            cut_params=cut_params,
            original_operations=GCodeService.engine_operations(job, operations)
        )

        return result

    @staticmethod
    def generate(job: Job, numbered: bool = False, dialect: Optional[str] = None) -> GenerationResult:
        """
        Generate G-code for a job.

        Args:
            numbered: Number the output folder by run order (see output_name)
            dialect: The G-code dialect to write. Defaults to the one the
                machine's controller takes

        Returns GenerationResult with main_gcode, subroutines dict, warnings
        and the dialect it is written in.
        """
        # Use the parameterized version with default behavior
        result = GCodeService.generate_with_params(job, numbered=numbered, dialect=dialect)

        # Add validation warnings to result
        validation_warnings = GCodeService.get_validation_warnings(job)
        result.warnings.extend(validation_warnings)

        return result

    @staticmethod
    def generate_and_save(job: Job, numbered: bool = False) -> Dict:
        """
        Generate G-code and save to filesystem.

        Returns dict with file paths and download info.
        """
        result = GCodeService.generate(job, numbered)

        machine = SettingsService.get_machine_settings()
        general = SettingsService.get_general_settings()

        # Create output directory
        directory = create_output_directory(
            machine.gcode_base_path,
            result.project_name
        )

        # Write main file
        main_path = write_main_file(directory, result.main_gcode)

        # Write subroutines
        subroutine_paths = []
        for number, content in result.subroutines.items():
            path = write_subroutine_file(directory, number, content)
            subroutine_paths.append(path)

        # Write config file for debugging
        config_data = GCodeService._build_config_data(job, machine, general)
        write_config_file(directory, config_data)

        return {
            'directory': directory,
            'main_file': main_path,
            'subroutines': subroutine_paths,
            'folder_name': result.project_name,
            'dialect': result.dialect,
            'warnings': result.warnings
        }

    @staticmethod
    def _build_config_data(job: Job, machine, general) -> Dict:
        """Build config data dict for debugging output."""
        material = job.part.material
        tool = job.tool

        # Get G-code params for the tool/material combo
        gcode_params = {}
        if tool and material:
            params = GCodeService.get_gcode_params(material, tool.size, tool.tool_type)
            if params:
                gcode_params = params

        return {
            'project': {
                'name': f"{job.part.name} / {job.name}",
                'type': job.job_type,
                'tube_void_skip': job.tube_void_skip,
                'working_length': job.part.working_length,
                'tube_orientation': job.tube_orientation,
                'tube_axis': job.tube_axis
            },
            'material': {
                'display_name': material.display_name if material else None,
                'base_material': material.base_material if material else None,
                'form': material.form if material else None,
                'thickness': material.thickness if material else None,
                'outer_width': material.outer_width if material else None,
                'outer_height': material.outer_height if material else None,
                'wall_thickness': material.wall_thickness if material else None
            } if material else {},
            'tool': {
                'tool_type': tool.tool_type if tool else None,
                'size': tool.size if tool else None,
                'size_unit': tool.size_unit if tool else 'in',
                'description': tool.description if tool else None,
                'tip_compensation': tool.tip_compensation if tool and tool.tool_type == 'drill' else None
            } if tool else {},
            'gcode_params': gcode_params,
            'machine': {
                'name': machine.name,
                'max_x': machine.max_x,
                'max_y': machine.max_y,
                'max_z': machine.max_z,
                'max_feed': machine.max_feed,
                'spindle_min_rpm': machine.spindle_min_rpm,
                'spindle_max_rpm': machine.spindle_max_rpm,
                'units': machine.units,
                'controller_type': machine.controller_type,
                'dialect': dialect_for_controller(machine.controller_type),
                'supports_subroutines': machine.supports_subroutines,
                'supports_canned_cycles': machine.supports_canned_cycles,
                'gcode_base_path': machine.gcode_base_path
            },
            'general': {
                'safety_height': general.safety_height,
                'travel_height': general.travel_height,
                'spindle_warmup_seconds': general.spindle_warmup_seconds,
                'circle_lead_in_type': general.circle_lead_in_type,
                'hexagon_lead_in_type': general.hexagon_lead_in_type,
                'line_lead_in_type': general.line_lead_in_type,
                'ramp_angle': general.ramp_angle,
                'first_pass_feed_factor': general.first_pass_feed_factor,
                'max_stepdown_factor': general.max_stepdown_factor,
                'corner_slowdown_enabled': general.corner_slowdown_enabled,
                'corner_feed_factor': general.corner_feed_factor,
                'arc_slowdown_enabled': general.arc_slowdown_enabled,
                'arc_feed_factor': general.arc_feed_factor,
                'allow_negative_coordinates': general.allow_negative_coordinates,
                'cut_through_buffer': general.cut_through_buffer,
                'rapid_clearance': general.rapid_clearance,
                'depth_allowance': general.depth_allowance
            },
            'operations': GCodeService.engine_operations(job)
        }

    @staticmethod
    def generate_download(job: Job) -> Tuple[bytes, str]:
        """
        Generate G-code for one job and package for download.

        Returns tuple of (zip_bytes, filename).
        """
        save_result = GCodeService.generate_and_save(job)

        # Package as zip
        zip_bytes = package_directories([save_result['directory']])
        filename = f"{save_result['folder_name']}.zip"

        return zip_bytes, filename

    @staticmethod
    def generate_part_download(part: Part) -> Tuple[bytes, str]:
        """
        Generate G-code for every job of a part and package it as one ZIP,
        with one folder per job, numbered in run order.

        Raises ValueError if the part has no jobs or any job can't be
        generated: a part is downloaded whole, or not at all.

        Returns tuple of (zip_bytes, filename).
        """
        if not part.jobs:
            raise ValueError("Part has no jobs")

        # Check every job before writing any files
        for job in part.jobs:
            errors = GCodeService.validate(job)
            if errors:
                raise ValueError(f"Job '{job.name}' can't be generated: {'; '.join(errors)}")

        directories = [
            GCodeService.generate_and_save(job, numbered=True)['directory']
            for job in part.jobs
        ]
        return package_directories(directories), f"{sanitize_project_name(part.name)}.zip"

    @staticmethod
    def get_gcode_preview(job: Job) -> Dict:
        """
        Generate G-code and return as preview (not saved to filesystem).

        Returns dict with main_gcode and subroutines for display.
        """
        result = GCodeService.generate(job)

        return {
            'main_gcode': result.main_gcode,
            'subroutines': {
                f"{num}.nc": content
                for num, content in result.subroutines.items()
            },
            'folder_name': result.project_name,
            'dialect': result.dialect,
            'warnings': result.warnings
        }
