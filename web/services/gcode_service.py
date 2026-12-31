"""G-code generation service."""
from typing import Dict, List, Optional, Tuple
import math
import os

from web.models import Job, Material, Part, Tool
from web.services.operation_service import OperationService
from web.services.settings_service import SettingsService
from web.services.tube_service import SAME, TubeService

from src.gcode_generator import (
    WebGCodeGenerator,
    GenerationSettings,
    ToolParams,
    GenerationResult
)
from src.pattern_expander import expand_all_operations
from src.constants import (
    CUTTING_PARAMS, JOB_TYPE_DRILL, TOOL_TYPE_DRILL, TOOL_TYPE_INFO, TUBE_AXIS_Y
)
from src.utils.multipass import get_material_depth, get_stored_material_depth
from src.utils.gcode_format import sanitize_project_name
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
            whole; 'point_id' is also None for a problem with a path, other
            than with rounding one of its corners)
        """
        issues = []

        def problem(message: str, operation: Optional[Dict] = None,
                    point_id: Optional[str] = None) -> None:
            issues.append({
                'message': message,
                'operation_id': operation.get('id') if operation else None,
                'point_id': point_id,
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
        if material and tool and not GCodeService.build_tool_params(material, tool):
            problem(f"{tool.description or f'The {tool.size:g} {tool.size_unit} tool'} has no speeds and feeds "
                    f"for {material.display_name}. A mentor adds them under Settings, Materials")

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

        # Validate coordinates are within machine bounds, and on a tube within the side
        max_x = machine.max_x
        max_y = machine.max_y
        allow_negative = general.allow_negative_coordinates
        bounds = 'machine bounds'
        side = TubeService.job_side(job)
        if side:
            bounds = f'side {side} of the tube'
            along = TubeService.axis(job.part)
            if along == TUBE_AXIS_Y:    # X here is along the tube, whichever way it lies
                max_x, max_y = max_y, max_x
            length = job.part.working_length
            if length and length > max_x:
                bounds += f' (the machine reaches {max_x:g}" along it, in {along.upper()})'
            max_x = min(max_x, length or max_x)
            max_y = min(max_y, TubeService.face_width(job.part, side))

        def check_extent(label: str, operation: Dict, point_id: Optional[str],
                         x: float, y: float, reach_x: float, reach_y: float) -> None:
            """Check a shape centred on x, y that reaches reach_x and reach_y from it."""
            if x + reach_x > max_x or y + reach_y > max_y:
                problem(f"{label} at ({x}, {y}) extends outside {bounds}", operation, point_id)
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
            if kind == 'line':
                for point_id, message in OperationService.path_problems(operation):
                    problem(message, operation, point_id)
            for point_id, shape in GCodeService.operation_shapes(operation):
                # A ramp comes down from beside the cut: that point must be reachable too
                entry = lead_in(kind, shape) if kind != 'drill' else None
                if entry and entry['type'] == 'ramp':
                    x, y = entry['start']
                    if x > max_x or y > max_y or (not allow_negative and (x < 0 or y < 0)):
                        problem(f"Ramp lead-in starts at ({x:.3f}, {y:.3f}), outside {bounds}. "
                                "Use the Trace lead-in, or change the ramp's approach angle",
                                operation, point_id)
                if kind == 'drill':
                    x, y = shape
                    if x > max_x or y > max_y:
                        problem(f"Drill point ({x}, {y}) exceeds {bounds}", operation, point_id)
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

                    # A cut across the end of a tube has the tool just past the end
                    past_end = tool.size if side and tool else 0
                    for p in points_to_check:
                        if p['x'] > max_x + past_end + 1e-9 or p['y'] > max_y + 1e-9:
                            problem(f"Line point ({p['x']:.3f}, {p['y']:.3f}) exceeds {bounds}",
                                    operation)
                        elif not allow_negative and (p['x'] < 0 or p['y'] < 0):
                            problem(f"Line point ({p['x']:.3f}, {p['y']:.3f}) has negative coordinate",
                                    operation)

        return issues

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

        # A rounded corner tighter than the tool, with the tool on its inside
        if not is_drill and job.tool:
            for operation in (operations if operations is not None else job.operations or []):
                if operation['type'] != 'line':
                    continue
                for index in OperationService.tight_corners(operation, job.tool.size):
                    warnings.append(
                        f"{operation.get('label') or 'Path'}, point {index + 1}: the tool can't cut "
                        f"an inside corner as tight as {operation['points'][index]['corner_radius']:g}\". "
                        f"It will leave its own radius there, {job.tool.size / 2:g}\"")

        # On a tube, a hole or cut over a side wall also cuts into the next side
        side = TubeService.job_side(job)
        if side and job.part.material.wall_thickness:
            wall = job.part.material.wall_thickness
            width = TubeService.face_width(job.part, side)
            reaches = {'circle': 'diameter', 'hexagon': 'flat_to_flat'}
            for operation in (operations if operations is not None else job.operations or []):
                kind = operation['type']
                if kind == 'line':
                    continue  # A path may be meant to run off the side, as a cut-off does
                near = 0
                for _, shape in GCodeService.operation_shapes(operation):
                    y = shape[1] if kind == 'drill' else shape['center_y']
                    reach = (job.tool.size if job.tool else 0) / 2 if kind == 'drill' \
                        else shape[reaches[kind]] / 2
                    if y - reach < wall - 1e-9 or y + reach > width - wall + 1e-9:
                        near += 1
                if near:
                    warnings.append(
                        f"{operation.get('label') or kind.capitalize()}: {near} of these "
                        f"{'is' if near == 1 else 'are'} over a side wall of the tube, and will "
                        "cut into the next side")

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
        return PreviewService.generate_svg(
            [GCodeService._strip(job.part, TubeService.job_side(job),
                                 [GCodeService._preview_job(job, 0, operations)])],
            coords_mode=coords_mode)

    @staticmethod
    def generate_part_preview(part: Part, jobs: List, coords_mode: str = 'off') -> Dict:
        """
        Generate one SVG preview of all of a part's jobs.

        A tube is drawn as its four sides, one above another, each with its
        own Y = 0. A side that is the same as its opposite shows that side's
        jobs mirrored, in the same colours and under the same ids.

        Args:
            part: The part
            jobs: Its jobs in run order: saved, or drafts of unsaved changes
                (``JobService.drafts``)
            coords_mode: 'off', 'feature' or 'toolpath'

        Returns:
            Dict with 'svg' and 'jobs': for each job its 'job_id', 'color'
            and, on a tube, the 'side' it is on
        """
        colors = {job.id: PreviewColors.for_job(index) for index, job in enumerate(jobs)}
        legend = [{'job_id': job.id, 'color': colors[job.id], 'side': TubeService.job_side(job)}
                  for job in jobs]
        run = TubeService.run_jobs(part, jobs)

        def previews(side: Optional[int]) -> List[Dict]:
            return [{**GCodeService._preview_job(job, 0), 'color': colors[job.id]}
                    for job in run if TubeService.job_side(job) == side]

        sides = TubeService.sides(part, jobs)
        if not sides:
            strips = [GCodeService._strip(part, None, previews(None))]
        else:
            strips = [GCodeService._strip(part, entry['side'], previews(entry['side']), entry)
                      for entry in sides]
        return {'svg': PreviewService.generate_svg(strips, coords_mode=coords_mode), 'jobs': legend}

    @staticmethod
    def part_warnings(part: Part, jobs: Optional[List] = None) -> List[str]:
        """What is not settled about a part as a whole: on a tube, its sides."""
        warnings = []
        sides = {entry['side']: entry for entry in TubeService.sides(part, jobs)}
        if sides and not part.working_length:
            warnings.append('The tube has no length. Edit the part to set it')
        for entry in sides.values():
            side, other = entry['side'], entry['opposite']
            if entry['answer'] is None:
                warnings.append(
                    f'Side {side}: nothing is decided. Add a job to it, or say that it has '
                    f'no cuts or is the same as side {other}')
            elif entry['answer'] == SAME and not sides[other]['job_count']:
                warnings.append(f'Side {side} is the same as side {other}, which has no jobs')
        return warnings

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
                {'severity': 'warning', 'message': warning, 'operation_id': None, 'point_id': None}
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
    def _strip(part: Part, side: Optional[int], jobs: List[Dict],
               entry: Optional[Dict] = None) -> Dict:
        """
        One strip of a drawing, as PreviewService takes it: the jobs and what
        they are drawn on.

        A tube is drawn laid flat, a side to a strip (X is its length, Y is
        across the side that is up). A sheet has no size of its own, so the
        machine bed is drawn.

        Args:
            side: The side of a tube; None for a sheet
            jobs: The jobs on it, from ``_preview_job``
            entry: The side as ``TubeService.sides`` gives it, to say what it is
        """
        if side is None:
            machine = SettingsService.get_machine_settings()
            return {'jobs': jobs, 'width': machine.max_x, 'height': machine.max_y}

        label = f'Side {side}'
        if entry:
            label += {
                'none': ': no cuts', 'same': f': same as side {entry["opposite"]}, mirrored',
                'cuts': '', None: ': not decided'}[entry['answer']]
        return {
            'jobs': jobs, 'label': label, 'fit_stock': True,
            'width': part.working_length or 12.0,  # Default 12" if not set
            'height': TubeService.face_width(part, side),
            'wall_thickness': part.material.wall_thickness,
        }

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
                preview['point_ids'] = OperationService.path_point_ids(operation)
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
    def build_generation_settings() -> GenerationSettings:
        """
        Build GenerationSettings from machine and general settings.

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
            arc_feed_factor=general.arc_feed_factor or 0.8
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
    def prepare_operations(job: Job) -> Dict:
        """
        Expand a job's operations.

        Returns expanded operations dict ready for generation.
        """
        return expand_all_operations(GCodeService.engine_operations(job))

    @staticmethod
    def output_name(job: Job, numbered: bool = False) -> str:
        """
        The name of the folder a job's G-code files go in, which is also in
        the path of every M98 subroutine call: "<part>_<job>". On a tube the
        side, and the machine axis the tube has to lie along, come between
        them: "<part>_Side2_AlongY_<job>".

        Args:
            numbered: Put the job's place in the run order first
                ("1_<part>_<job>"), for a download of every job of a part
        """
        side = TubeService.job_side(job)
        place = f"_Side{side}_Along{TubeService.axis(job.part).upper()}" if side else ''
        name = f"{job.part.name}{place}_{job.name}"
        if numbered:
            # A tube's run order is side by side (TubeService.run_jobs)
            name = f"{getattr(job, 'run_number', job.position + 1)}_{name}"
        return sanitize_project_name(name)

    @staticmethod
    def generate_with_params(
        job: Job,
        cut_params: Optional[ToolParams] = None,
        drill_params: Optional[ToolParams] = None,
        output_name_suffix: str = '',
        skip_validation: bool = False,
        numbered: bool = False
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
        gen_settings = GCodeService.build_generation_settings()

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
        expanded = GCodeService.prepare_operations(job)

        # Create generator with optional name suffix
        generator = WebGCodeGenerator(
            settings=gen_settings,
            project_name=GCodeService.output_name(job, numbered) + output_name_suffix,
            material_depth=material_depth,
            along_y_width=TubeService.face_width(job.part, job.tube_side)
            if TubeService.axis(job.part) == TUBE_AXIS_Y else None
        )

        # Generate G-code
        result = generator.generate(
            expanded_ops=expanded,
            drill_params=drill_params,
            cut_params=cut_params,
            original_operations=GCodeService.engine_operations(job)
        )

        return result

    @staticmethod
    def generate(job: Job, numbered: bool = False) -> GenerationResult:
        """
        Generate G-code for a job.

        Returns GenerationResult with main_gcode, subroutines dict, and warnings.
        """
        # Use the parameterized version with default behavior
        result = GCodeService.generate_with_params(job, numbered=numbered)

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
                'working_length': job.part.working_length,
                'tube_side': TubeService.job_side(job),
                'tube_axis': TubeService.axis(job.part)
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
                'units': machine.units,
                'controller_type': machine.controller_type,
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
                'cut_through_buffer': general.cut_through_buffer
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
        with one folder per job, numbered in run order. A tube is run side by
        side, and a side that is the same as its opposite has that side's
        jobs, mirrored.

        Raises ValueError if the part has no jobs or any job can't be
        generated: a part is downloaded whole, or not at all.

        Returns tuple of (zip_bytes, filename).
        """
        if not part.jobs:
            raise ValueError("Part has no jobs")

        # Check every job before writing any files
        jobs = TubeService.run_jobs(part)
        for job in jobs:
            errors = GCodeService.validate(job)
            if errors:
                raise ValueError(f"Job '{job.name}' can't be generated: {'; '.join(errors)}")

        directories = [
            GCodeService.generate_and_save(job, numbered=True)['directory'] for job in jobs]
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
            'warnings': result.warnings
        }
