"""G-code generation module for CNC machining operations.

This module orchestrates G-code generation from project data, supporting:
- Drilling operations with peck cycles
- Circular cuts with multi-pass
- Hexagonal cuts with tool compensation
- Line cuts with arc support
- M98 subroutine calls for repeated operations
"""
import math
from typing import Dict, List, Tuple, Optional
from dataclasses import dataclass, field

from .constants import DIALECT_GRBLHAL, DIALECT_MACH3
from .hexagon_generator import calculate_compensated_vertices
from .models import Source
from .pattern_expander import expand_drill_operations, expand_linear_pattern
from .utils.multipass import calculate_num_passes, calculate_pass_depths
from .utils.tool_compensation import calculate_cut_radius, compensate_line_path
from .utils.gcode_format import (
    format_coordinate,
    generate_header,
    generate_footer,
    generate_hold_dwell,
    generate_rapid_move,
    generate_linear_move,
    generate_subroutine_call,
    generate_surface_approach,
    sanitize_project_name
)
from .utils.arc_utils import calculate_arc_direction, close_path_arcs
from .utils.subroutine_generator import (
    get_next_subroutine_number,
    build_subroutine_path,
    generate_peck_drill_subroutine,
    generate_circle_pass_subroutine,
    generate_hexagon_pass_subroutine,
    generate_subroutine_file,
    subroutine_body
)
from .utils.validators import validate_arc_geometry
from .utils.lead_in import (
    _user_angle_to_math_angle,
    calculate_lead_in_distance,
    calculate_circle_lead_in_point,
    calculate_hexagon_lead_in_point,
    calculate_line_lead_in_point,
    is_closed_path
)
from .utils.trace import (
    TraceSegment,
    calculate_trace_laps,
    generate_circle_lap,
    generate_flat_lap,
    generate_trace_pass,
    polygon_start_at_angle,
    reverse_trace,
    trace_length
)
from .utils.corner_detection import generate_corner_slowdown_points
from .utils.safety import create_safety_coordinator, FeedContext


@dataclass
class GenerationSettings:
    """Settings needed for G-code generation."""
    safety_height: float
    travel_height: float
    spindle_warmup_seconds: int
    supports_subroutines: bool
    supports_canned_cycles: bool
    gcode_base_path: str
    max_x: float
    max_y: float
    # Per-cut-type lead-in settings
    circle_lead_in_type: str = 'trace'  # 'none', 'ramp', 'trace'
    hexagon_lead_in_type: str = 'trace'  # 'none', 'ramp', 'trace'
    line_lead_in_type: str = 'trace'  # 'none', 'ramp', 'trace'
    # Entry angle of a ramp, and the steepest slope of a trace, in degrees (2-5° recommended)
    ramp_angle: float = 3.0
    first_pass_feed_factor: float = 0.7  # Reduce first pass feed to 70%
    max_stepdown_factor: float = 0.5  # Warn if pass_depth > 50% of tool diameter
    corner_slowdown_enabled: bool = True
    corner_feed_factor: float = 0.5  # Reduce feed to 50% at sharp corners
    arc_slowdown_enabled: bool = True
    arc_feed_factor: float = 0.8  # Reduce feed to 80% on arcs
    # How the program is written down. The moves are the same in each: grblHAL
    # has no subroutine files, so each loop is written out in full
    dialect: str = DIALECT_MACH3
    # How far above the surface every rapid stays; the tool is fed the rest of
    # the way down. 0 rapids to the surface itself
    rapid_clearance: float = 0.0


@dataclass
class ToolParams:
    """Tool-specific cutting parameters."""
    spindle_speed: int
    feed_rate: float
    plunge_rate: float
    pecking_depth: Optional[float] = None  # For drills
    pass_depth: Optional[float] = None      # For end mills
    tool_diameter: float = 0.125


@dataclass
class GenerationResult:
    """Result of G-code generation."""
    main_gcode: str
    subroutines: Dict[int, str]  # number -> content
    project_name: str
    warnings: List[str]
    dialect: str = DIALECT_MACH3
    # For each line of main_gcode, in order, the operation and point that
    # wrote it; None for a line that belongs to none (the header, the footer).
    # Kept beside the program, never in it: G-code has no comments
    sources: List[Optional[Source]] = field(default_factory=list)

    def source_at(self, line: int) -> Optional[Source]:
        """
        What wrote a line of the main program.

        Args:
            line: The line, from 1, as gcode_reader numbers it. For Mach3 a
                move in a subroutine has the line of the call that ran it
        """
        return self.sources[line - 1] if 0 < line <= len(self.sources) else None


@dataclass
class PathMove:
    """A single move in a cutting path."""
    x: float
    y: float
    move_type: str = 'linear'  # 'linear', 'arc', 'full_circle'
    # Arc params (when move_type is 'arc' or 'full_circle')
    arc_center_x: Optional[float] = None
    arc_center_y: Optional[float] = None
    arc_direction: Optional[str] = None  # 'G02', 'G03', or None for auto
    i_offset: Optional[float] = None  # For full_circle
    j_offset: Optional[float] = None
    corner_feed_factor: float = 1.0  # For corner slowdown


@dataclass
class LeadInConfig:
    """Lead-in strategy configuration."""
    # 'none' (plunge at the profile start), 'ramp' (straight ramp from
    # lead_in_point to the profile start) or 'trace' (down along the profile
    # itself, from the profile start: see utils/trace.py)
    lead_in_type: str = 'none'
    lead_in_point: Optional[Tuple[float, float]] = None
    approach_angle: float = 90  # Direction tool approaches from (0=top, 90=right)


@dataclass
class CutPathConfig:
    """Complete cutting path configuration."""
    moves: List[PathMove]
    profile_start: Tuple[float, float]
    lead_in: LeadInConfig
    is_closed: bool = True
    apply_corner_slowdown: bool = False
    shape_type: str = 'generic'  # 'circle', 'hexagon', 'line'
    depth: Optional[float] = None  # How deep the cut goes; None cuts through the material


class WebGCodeGenerator:
    """G-code generator for web application integration."""

    def __init__(
        self,
        settings: GenerationSettings,
        project_name: str,
        material_depth: float
    ):
        """
        Initialize the generator.

        Args:
            settings: Generation settings from database
            project_name: Name of the project (will be sanitized)
            material_depth: Depth of material to cut through
        """
        self.settings = settings
        self.project_name = sanitize_project_name(project_name)
        self.material_depth = material_depth
        self.subroutines: Dict[int, str] = {}
        # Path of each subroutine that cuts can share, by what it cuts
        self._shared_subroutine_paths: Dict[Tuple, str] = {}
        self.used_subroutine_numbers: List[int] = []
        self.warnings: List[str] = []
        # What wrote the lines given back so far: (source, how many lines),
        # in the order they were written (see _wrote and generate)
        self._spans: List[Tuple[Optional[Source], int]] = []
        # The grblHAL program is the Mach3 program with its loops written
        # out, so it is planned as loops whatever the machine setting says
        self.loops = settings.supports_subroutines or settings.dialect == DIALECT_GRBLHAL
        # Default lead-in distance (will be recalculated in generate() based on pass_depth)
        self.lead_in_distance = 0.25
        # Safety coordinator for feed rate adjustments
        self.safety_coordinator = create_safety_coordinator(settings)

    def _wrote(self, source: Optional[Source], lines: List[str]) -> List[str]:
        """
        Note that one cut wrote these lines of the main program. Every hole,
        circle, hexagon and path goes through here, in the order it is written.

        Args:
            source: The operation and point the cut comes from, if it is known
            lines: All of the cut's lines, and nothing else

        Returns:
            The lines, unchanged
        """
        self._spans.append((source, len(lines)))
        return lines

    def _get_adjusted_feed(
        self,
        base_feed_rate: float,
        pass_num: int,
        is_arc: bool = False,
        corner_factor: float = 1.0
    ) -> float:
        """
        Get the feed rate with all safety adjustments applied.

        This is the main method for getting feed rates with safety features.
        It uses the safety coordinator to apply all enabled adjustments.

        Args:
            base_feed_rate: Normal feed rate
            pass_num: Zero-indexed pass number
            is_arc: True if this is an arc move (G02/G03)
            corner_factor: Corner severity factor (1.0 = not a corner)

        Returns:
            Adjusted feed rate with all applicable safety reductions
        """
        context = FeedContext(
            base_feed=base_feed_rate,
            pass_num=pass_num,
            is_arc=is_arc,
            corner_factor=corner_factor
        )
        return self.safety_coordinator.get_adjusted_feed(base_feed_rate, context)

    def _segment_feed(self, params: ToolParams, pass_num: int, cutting: bool = True):
        """
        The feed for each segment of a cut on one pass, with the safety
        adjustments. A move that is not cutting (it goes back along a channel
        already cut) does not slow for corners.
        """
        return lambda segment: self._get_adjusted_feed(
            params.feed_rate, pass_num,
            is_arc=segment.is_arc,
            corner_factor=segment.corner_feed_factor if cutting else 1.0
        )

    def _generate_passes(
        self,
        pass_lines,
        num_passes: int,
        operation_type: str,
        period: int = 1
    ) -> List[str]:
        """
        Put the passes of a cut into the main program, as a subroutine where
        they repeat.

        The first pass is inline when it differs from the ones after it (its
        feed is reduced, say). The passes after it are a subroutine, called
        once per repeat and shared by every cut that makes the same moves.
        Without subroutines every pass is inline.

        Args:
            pass_lines: pass_lines(pass_num) gives the G-code of one pass. It
                must leave the tool where the next pass expects it
            num_passes: How many passes the cut takes
            operation_type: 'circular', 'hexagonal' or 'line' (subroutine numbering)
            period: After how many passes the G-code repeats (2 for a cut
                whose passes alternate direction)

        Returns:
            List of G-code lines for main file
        """
        lines = []
        done = 0
        if pass_lines(0) != pass_lines(period):
            lines.extend(pass_lines(0))
            done = 1
        calls = (num_passes - done) // period
        if calls and self.loops:
            repeated = [line for pass_num in range(done, done + period) for line in pass_lines(pass_num)]
            lines.extend(self._repeat(
                operation_type, tuple(repeated), generate_subroutine_file(repeated), calls))
            done += calls * period
        for pass_num in range(done, num_passes):
            lines.extend(pass_lines(pass_num))
        return lines

    def _generate_path_cut(
        self,
        config: CutPathConfig,
        params: ToolParams,
        hold_time: float,
        operation_type: str
    ) -> List[str]:
        """
        Generate a ramp or plunge cut of any shape (a trace is _generate_trace_cut).

        Every pass is made the same way: the tool goes down one pass depth at
        the entry (straight down at the profile start for a plunge, or along
        the ramp from the lead-in point), then cuts the path from start to
        end. Between passes the tool gets back to the entry without lifting:

        - A closed path ends where it starts. After a ramp the tool also goes
          back out to the lead-in point, as it does after the last pass.
        - An open path ends away from its start, so before each pass after
          the first the tool goes back along the channel it has just cut, and
          on to the lead-in point for a ramp.

        Args:
            config: The cut's path configuration
            params: Cutting parameters
            hold_time: Seconds to dwell before cutting
            operation_type: 'circular', 'hexagonal' or 'line' (subroutine numbering)

        Returns:
            List of G-code lines for main file
        """
        segments = self._trace_segments(config)
        closed = config.is_closed
        depth = config.depth or self.material_depth
        num_passes = calculate_num_passes(depth, params.pass_depth or 0.025)
        pass_depth = depth / num_passes
        profile_x, profile_y = config.profile_start

        lead_in_point = None
        if config.lead_in.lead_in_type == 'ramp':
            lead_in_point = config.lead_in.lead_in_point
        entry_x, entry_y = lead_in_point or config.profile_start

        entry_words = f"Z{format_coordinate(-pass_depth)} F{format_coordinate(params.plunge_rate, 1)}"
        if lead_in_point:
            entry_words = (
                f"X{format_coordinate(profile_x - entry_x)} "
                f"Y{format_coordinate(profile_y - entry_y)} {entry_words}"
            )

        def path_pass(pass_num: int) -> List[str]:
            feed_for = self._segment_feed(params, pass_num)
            to_lead_in_point = []
            if lead_in_point:
                to_lead_in_point = [generate_linear_move(
                    x=entry_x, y=entry_y, feed=self._get_adjusted_feed(params.feed_rate, pass_num))]

            lines = []
            if pass_num > 0 and not closed:
                lines.extend(generate_flat_lap(
                    reverse_trace(segments), self._segment_feed(params, pass_num, cutting=False)))
                lines.extend(to_lead_in_point)
            lines.extend(["G91", f"G01 {entry_words}", "G90"])
            lines.extend(generate_flat_lap(segments, feed_for))
            if closed:
                lines.extend(to_lead_in_point)
            return lines

        lines = [
            generate_rapid_move(x=entry_x, y=entry_y, z=self.settings.travel_height),
            *self._to_surface(params),
        ]
        if hold_time > 0:
            lines.append(generate_hold_dwell(hold_time, self.settings.dialect))
        lines.extend(self._generate_passes(path_pass, num_passes, operation_type))
        lines.append(generate_rapid_move(z=self.settings.safety_height))
        return lines

    def _circle_to_path_config(
        self,
        circle: Dict[str, float],
        params: ToolParams
    ) -> CutPathConfig:
        """
        Convert circle data to unified path configuration.

        Args:
            circle: Circle dict with center_x, center_y, diameter, compensation
            params: Tool parameters

        Returns:
            CutPathConfig for the circle
        """
        cx, cy = circle['center_x'], circle['center_y']
        compensation = circle.get('compensation', 'interior')
        cut_radius = calculate_cut_radius(circle['diameter'], params.tool_diameter, compensation)

        # Determine lead-in settings (per-operation or global)
        lead_in_mode = circle.get('lead_in_mode', 'auto')
        if lead_in_mode == 'manual':
            lead_in_type = circle.get('lead_in_type', 'trace')
            approach_angle = circle.get('lead_in_approach_angle', 90)
        else:
            lead_in_type = self.settings.circle_lead_in_type
            approach_angle = 90  # Default for auto mode

        # Convert approach angle to math angle for profile start calculation
        # User angle convention: 0° = top, 90° = right (clockwise)
        # Math convention: 0° = right, 90° = top (counter-clockwise)
        math_angle = math.radians(90 - approach_angle)

        # Profile start at approach angle position
        profile_start = (
            cx + cut_radius * math.cos(math_angle),
            cy + cut_radius * math.sin(math_angle)
        )

        # Configure lead-in
        if lead_in_type == 'trace' and cut_radius <= 0:
            self.warnings.append(
                f"Circle d={circle['diameter']}\" is no bigger than the tool: plunging instead of tracing"
            )
            lead_in_type = 'none'

        lead_in = LeadInConfig(lead_in_type='none', approach_angle=approach_angle)
        if lead_in_type == 'trace':
            # Down along the circle itself: the entry starts at the profile start
            lead_in = LeadInConfig(lead_in_type='trace', approach_angle=approach_angle)
        elif lead_in_type == 'ramp' and self.lead_in_distance > 0:
            lead_in_point = calculate_circle_lead_in_point(
                cx, cy, cut_radius, self.lead_in_distance, approach_angle
            )
            lead_in = LeadInConfig(
                lead_in_type='ramp',
                lead_in_point=lead_in_point,
                approach_angle=approach_angle
            )

        # Circle is a single full-circle move with I/J pointing to center from approach angle
        i_offset = -cut_radius * math.cos(math_angle)
        j_offset = -cut_radius * math.sin(math_angle)
        moves = [PathMove(
            x=profile_start[0],
            y=profile_start[1],
            move_type='full_circle',
            i_offset=i_offset,
            j_offset=j_offset
        )]

        return CutPathConfig(
            moves=moves,
            profile_start=profile_start,
            lead_in=lead_in,
            is_closed=True,
            apply_corner_slowdown=False,
            shape_type='circle',
            depth=self._cut_depth(circle)
        )

    def _hexagon_to_path_config(
        self,
        hexagon: Dict[str, float],
        params: ToolParams
    ) -> CutPathConfig:
        """
        Convert hexagon data to unified path configuration.

        Args:
            hexagon: Hexagon dict with center_x, center_y, flat_to_flat, compensation
            params: Tool parameters

        Returns:
            CutPathConfig for the hexagon
        """
        cx, cy = hexagon['center_x'], hexagon['center_y']
        flat_to_flat = hexagon['flat_to_flat']
        compensation = hexagon.get('compensation', 'interior')

        vertices = calculate_compensated_vertices(
            cx, cy, flat_to_flat, params.tool_diameter, compensation
        )
        profile_start = vertices[0]

        # Determine lead-in settings (per-operation or global)
        lead_in_mode = hexagon.get('lead_in_mode', 'auto')
        if lead_in_mode == 'manual':
            lead_in_type = hexagon.get('lead_in_type', 'trace')
            approach_angle = hexagon.get('lead_in_approach_angle', 90)
        else:
            lead_in_type = self.settings.hexagon_lead_in_type
            approach_angle = 90  # Default for auto mode

        # Configure lead-in
        if lead_in_type == 'trace' and compensation == 'interior' and flat_to_flat <= params.tool_diameter:
            self.warnings.append(
                f"Hexagon ftf={flat_to_flat}\" is no bigger than the tool: plunging instead of tracing"
            )
            lead_in_type = 'none'

        lead_in = LeadInConfig(lead_in_type='none', approach_angle=approach_angle)
        if lead_in_type == 'trace':
            # Down along the hexagon itself, starting where the approach angle
            # meets it (the middle of the right-hand flat by default)
            profile_start, vertices = polygon_start_at_angle(vertices, (cx, cy), approach_angle)
            vertices = [profile_start] + vertices
            lead_in = LeadInConfig(lead_in_type='trace', approach_angle=approach_angle)
        elif lead_in_type == 'ramp' and self.lead_in_distance > 0:
            lead_in_point = calculate_hexagon_lead_in_point(
                vertices, self.lead_in_distance,
                center=(cx, cy), approach_angle=approach_angle if lead_in_mode == 'manual' else None
            )
            lead_in = LeadInConfig(
                lead_in_type='ramp',
                lead_in_point=lead_in_point,
                approach_angle=approach_angle
            )

        # Build moves for hexagon: traverse all vertices and close
        moves = []
        for i in range(1, len(vertices)):
            vx, vy = vertices[i]
            moves.append(PathMove(x=vx, y=vy, move_type='linear'))
        # Close back to start
        moves.append(PathMove(x=profile_start[0], y=profile_start[1], move_type='linear'))

        return CutPathConfig(
            moves=moves,
            profile_start=profile_start,
            lead_in=lead_in,
            is_closed=True,
            apply_corner_slowdown=False,
            shape_type='hexagon',
            depth=self._cut_depth(hexagon)
        )

    def _line_to_path_config(
        self,
        path: List[Dict],
        params: ToolParams,
        compensation: str = 'none',
        operation: Optional[Dict] = None
    ) -> CutPathConfig:
        """
        Convert line path data to unified path configuration.

        Args:
            path: List of path points (already compensated if needed)
            params: Tool parameters
            compensation: Compensation type for lead-in calculation
            operation: Optional operation dict with lead-in settings

        Returns:
            CutPathConfig for the line
        """
        if not path:
            return CutPathConfig(
                moves=[],
                profile_start=(0, 0),
                lead_in=LeadInConfig(),
                is_closed=False,
                shape_type='line'
            )

        # Pre-process path for corner slowdown
        if self.settings.corner_slowdown_enabled:
            processed_path = generate_corner_slowdown_points(path, angle_threshold=120.0)
        else:
            processed_path = path

        start_x = processed_path[0].get('x', 0)
        start_y = processed_path[0].get('y', 0)
        profile_start = (start_x, start_y)
        path_is_closed = is_closed_path(processed_path)

        # Determine lead-in settings (per-operation or global)
        if operation:
            lead_in_mode = operation.get('lead_in_mode', 'auto')
        else:
            lead_in_mode = 'auto'

        if lead_in_mode == 'manual' and operation:
            lead_in_type = operation.get('lead_in_type', 'ramp')
            approach_angle = operation.get('lead_in_approach_angle', 90)
        else:
            lead_in_type = self.settings.line_lead_in_type
            approach_angle = None  # Use automatic direction for auto mode

        # Configure lead-in
        lead_in = LeadInConfig(lead_in_type='none', approach_angle=approach_angle or 90)
        use_lead_in = lead_in_type == 'ramp' and self.lead_in_distance > 0

        if lead_in_type == 'trace' and len(processed_path) > 1:
            # Down along the path itself, from its first point
            lead_in = LeadInConfig(lead_in_type='trace', approach_angle=approach_angle or 90)
        elif use_lead_in:
            lead_in_point = calculate_line_lead_in_point(
                processed_path, self.lead_in_distance, compensation, approach_angle
            )
            lead_in = LeadInConfig(
                lead_in_type='ramp',
                lead_in_point=lead_in_point,
                approach_angle=approach_angle or 90
            )

        # Build moves from path points
        moves = []
        for point in processed_path[1:]:
            x = point.get('x', 0)
            y = point.get('y', 0)
            line_type = point.get('line_type', 'straight')
            corner_factor = point.get('corner_feed_factor', 1.0)

            if line_type == 'arc':
                moves.append(PathMove(
                    x=x,
                    y=y,
                    move_type='arc',
                    arc_center_x=point.get('arc_center_x'),
                    arc_center_y=point.get('arc_center_y'),
                    arc_direction=point.get('arc_direction'),
                    corner_feed_factor=corner_factor
                ))
            else:
                moves.append(PathMove(
                    x=x,
                    y=y,
                    move_type='linear',
                    corner_feed_factor=corner_factor
                ))

        return CutPathConfig(
            moves=moves,
            profile_start=profile_start,
            lead_in=lead_in,
            is_closed=path_is_closed,
            apply_corner_slowdown=self.settings.corner_slowdown_enabled,
            shape_type='line',
            depth=self._cut_depth(operation)
        )

    def generate_drill_gcode(
        self,
        drill_points: List[Tuple[float, float]],
        params: ToolParams,
        operations: List[Dict] = None
    ) -> List[str]:
        """
        Generate G-code for drilling operations.

        Args:
            drill_points: List of (x, y) drill coordinates
            params: Drilling parameters
            operations: Original operations (for pattern detection)

        Returns:
            List of G-code lines for main file
        """
        if not drill_points:
            return []

        lines = []
        pecking_depth = params.pecking_depth or 0.05

        # Calculate peck sequence
        pecks = calculate_pass_depths(self.material_depth, pecking_depth)

        # Check if we should use subroutines
        use_subroutines = (
            self.loops and
            operations and
            len(drill_points) > 1
        )

        if use_subroutines and operations:
            # Generate subroutine-based drilling
            lines.extend(self._generate_drill_with_subroutines(
                drill_points, params, pecks, operations
            ))
        else:
            # Generate inline drilling
            lines.extend(self._generate_drill_inline(
                drill_points, params, pecks, operations
            ))

        return lines

    def _drill_hole(
        self,
        x: float,
        y: float,
        params: ToolParams,
        pecks: List[float]
    ) -> List[str]:
        """One hole, pecked, in the main program. The tool ends above it at the safety height."""
        lines = [
            generate_rapid_move(x=x, y=y, z=self.settings.travel_height),
            *self._to_surface(params),
        ]
        for peck_depth in pecks:
            lines.append(generate_linear_move(z=-peck_depth, feed=params.plunge_rate))
            lines.append(generate_rapid_move(z=self.settings.safety_height))
            if peck_depth < pecks[-1]:  # Not the last peck
                lines.extend(self._to_surface(params))
        return lines

    def _generate_drill_inline(
        self,
        points: List[Tuple[float, float]],
        params: ToolParams,
        pecks: List[float],
        operations: Optional[List[Dict]] = None
    ) -> List[str]:
        """Generate inline (no subroutine) drilling G-code."""
        # A hole is only its place by now: find what it came from by where it is
        sources = {
            point: Source.of(op)
            for op in reversed(operations or [])
            for point in expand_drill_operations([op])
        }
        lines = []
        for x, y in points:
            lines.extend(self._wrote(sources.get((x, y)), self._drill_hole(x, y, params, pecks)))
        return lines

    def _drill_row(
        self,
        holes: List[Tuple[float, float]],
        axis: str,
        spacing: float,
        params: ToolParams,
        pecks: List[float]
    ) -> List[str]:
        """
        A row of evenly spaced holes. The subroutine drills a hole and moves
        on to the next, so it drills every hole but the last: that one is
        drilled in the main program, and the tool goes no further than it.

        Args:
            holes: The (x, y) of each hole, in order
            axis: Direction of the row ('x', 'x+', 'x-', 'y', 'y+', 'y-')
            spacing: Distance between holes
        """
        lines = []
        if len(holes) > 1:
            # Rows with the same spacing and direction share one subroutine
            content = generate_peck_drill_subroutine(
                pecks, params.plunge_rate, self.settings.travel_height, axis, spacing,
                rapid_clearance=self.settings.rapid_clearance
            )
            lines.append(generate_rapid_move(
                x=holes[0][0], y=holes[0][1], z=self.settings.travel_height
            ))
            lines.extend(self._repeat('drill', (content,), content, len(holes) - 1))
        lines.extend(self._drill_hole(*holes[-1], params, pecks))
        return lines

    def _generate_drill_with_subroutines(
        self,
        points: List[Tuple[float, float]],
        params: ToolParams,
        pecks: List[float],
        operations: List[Dict]
    ) -> List[str]:
        """
        Generate subroutine-based drilling G-code.

        Args:
            points: The holes to drill. A hole of an operation that is not
                among them is left out (it is over the hollow of a tube)
            operations: The drill operations, for the rows among them
        """
        lines = []

        def place(hole: Tuple[float, float]) -> Tuple[float, float]:
            return (round(hole[0], 6), round(hole[1], 6))

        wanted = {place(hole) for hole in points}

        def drill_row(holes: List[Tuple[float, float]], axis: str, spacing: float) -> List[str]:
            """A row as a loop if every hole of it is drilled; else its holes one by one."""
            kept = [hole for hole in holes if place(hole) in wanted]
            if len(kept) == len(holes):
                return self._drill_row(holes, axis, spacing, params, pecks)
            return [line for hole in kept for line in self._drill_hole(*hole, params, pecks)]

        for op in operations:
            op_type = op.get('type', 'single')
            source = Source.of(op)

            if op_type == 'single':
                if place((op['x'], op['y'])) in wanted:
                    lines.extend(self._wrote(
                        source, self._drill_hole(op['x'], op['y'], params, pecks)))

            elif op_type == 'pattern_linear':
                holes = expand_linear_pattern(
                    op['start_x'], op['start_y'], op['axis'], op['spacing'], op['count']
                )
                lines.extend(self._wrote(source, drill_row(holes, op['axis'], op['spacing'])))

            elif op_type == 'pattern_grid':
                # One row at a time, each along X
                for row in range(op['y_count']):
                    holes = expand_linear_pattern(
                        op['start_x'], op['start_y'] + row * op['y_spacing'],
                        'x', op['x_spacing'], op['x_count']
                    )
                    lines.extend(self._wrote(source, drill_row(holes, 'x', op['x_spacing'])))

        return lines

    def generate_circular_gcode(
        self,
        circles: List[Dict[str, float]],
        params: ToolParams
    ) -> List[str]:
        """
        Generate G-code for circular cuts, in the order given.

        Supports three entry types:
        - trace: Down along the cut circle itself (see utils/trace.py)
        - ramp: Straight ramp from a point outside the circle
        - none: Vertical plunge (highest risk of tool breakage)

        Args:
            circles: List of dicts with center_x, center_y, diameter, and optional compensation
            params: Cutting parameters

        Returns:
            List of G-code lines for main file
        """
        lines = []
        for circle in circles:
            lines.extend(self._wrote(Source.of(circle), self._generate_circle(circle, params)))
        return lines

    def _generate_circle(
        self,
        circle: Dict[str, float],
        params: ToolParams
    ) -> List[str]:
        """
        Generate G-code for one circle, choosing how by its lead-in.

        Args:
            circle: Circle dict with center_x, center_y, diameter, etc.
            params: Cutting parameters

        Returns:
            List of G-code lines for main file
        """
        config = self._circle_to_path_config(circle, params)
        if config.lead_in.lead_in_type == 'trace':
            return self._generate_trace_cut(config, params, circle.get('hold_time', 0), 'circular')
        if circle.get('lead_in_mode') == 'manual' or not self.loops:
            return self._generate_path_cut(config, params, circle.get('hold_time', 0), 'circular')
        return self._generate_circle_with_subroutine(circle, params)

    def _cut_depth(self, cut: Optional[Dict]) -> float:
        """How deep one cut goes: its own depth if it has one, else through the material."""
        return (cut or {}).get('depth') or self.material_depth

    def _shared_subroutine(self, operation_type: str, key: Tuple, content: str) -> str:
        """
        Path of the subroutine for `key`, storing `content` as a new
        subroutine the first time the key is seen. Cuts that would run the
        same subroutine share one.

        Args:
            operation_type: 'circular', 'hexagonal' or 'line': the range the
                subroutine's number comes from
            key: What the subroutine cuts
            content: The subroutine file
        """
        key = (operation_type,) + key
        if key not in self._shared_subroutine_paths:
            sub_num = get_next_subroutine_number(operation_type, self.used_subroutine_numbers)
            self.used_subroutine_numbers.append(sub_num)
            self.subroutines[sub_num] = content
            self._shared_subroutine_paths[key] = build_subroutine_path(
                self.settings.gcode_base_path, self.project_name, sub_num
            )
        return self._shared_subroutine_paths[key]

    def _to_surface(self, params: ToolParams) -> List[str]:
        """The tool down to the surface of the stock, as near as a rapid may go and fed from there."""
        return generate_surface_approach(self.settings.rapid_clearance, params.plunge_rate)

    def _repeat(self, operation_type: str, key: Tuple, content: str, count: int) -> List[str]:
        """
        The lines that run a subroutine `count` times. For Mach3, one M98
        call of a subroutine file (see _shared_subroutine). For grblHAL,
        which has no files to call, the subroutine's commands written out
        `count` times: the same moves.

        Args:
            operation_type: 'drill', 'circular', 'hexagonal' or 'line'
            key: What the subroutine cuts
            content: The subroutine file
            count: How many times it runs
        """
        if self.settings.dialect == DIALECT_GRBLHAL:
            return subroutine_body(content) * count
        return [generate_subroutine_call(
            self._shared_subroutine(operation_type, key, content), count)]

    @staticmethod
    def _trace_segments(config: CutPathConfig) -> List[TraceSegment]:
        """A cut's path as the segments a trace follows, each with its ends and any arc resolved."""
        segments = []
        position = config.profile_start
        for move in config.moves:
            end = (move.x, move.y)
            center = direction = None
            if move.move_type == 'full_circle':
                center = (position[0] + move.i_offset, position[1] + move.j_offset)
                direction = 'G02'
            elif move.move_type == 'arc':
                center = (
                    move.arc_center_x if move.arc_center_x is not None else move.x,
                    move.arc_center_y if move.arc_center_y is not None else move.y
                )
                direction = calculate_arc_direction(position, end, center, move.arc_direction)
            segments.append(TraceSegment(
                start=position, end=end, center=center, direction=direction,
                corner_feed_factor=move.corner_feed_factor
            ))
            position = end
        return segments

    def _generate_trace_cut(
        self,
        config: CutPathConfig,
        params: ToolParams,
        hold_time: float,
        operation_type: str
    ) -> List[str]:
        """
        Generate a cut that goes down along its own path (see utils/trace.py).

        Each pass is laps of the path that descend one pass depth; one flat
        lap at exactly full depth finishes the cut. A closed path is lapped
        round and round. An open path is traced there and back, at least
        twice a pass; with an odd number of laps per pass the passes
        alternate between its two ends.

        The first pass is inline when its feed is reduced. The passes after
        it are a subroutine, shared by every cut that makes the same moves
        (the moves are relative, so the same shape anywhere on the part).

        Args:
            config: The cut's path configuration
            params: Cutting parameters
            hold_time: Seconds to dwell before cutting
            operation_type: 'circular', 'hexagonal' or 'line' (subroutine numbering)

        Returns:
            List of G-code lines for main file
        """
        segments = self._trace_segments(config)
        closed = config.is_closed
        depth = config.depth or self.material_depth
        num_passes = calculate_num_passes(depth, params.pass_depth or 0.025)
        pass_depth = depth / num_passes
        laps = calculate_trace_laps(
            trace_length(segments), pass_depth, self.settings.ramp_angle, closed)
        # Passes repeat exactly, unless an open path ends each pass at its other end
        period = 1 if closed or laps % 2 == 0 else 2

        def trace_pass(pass_num: int) -> List[str]:
            return generate_trace_pass(
                segments, pass_depth, laps, self._segment_feed(params, pass_num), params.plunge_rate,
                closed=closed, from_end=(pass_num * laps) % 2 == 1
            )

        start_x, start_y = config.profile_start
        lines = [
            generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height),
            *self._to_surface(params),
        ]
        if hold_time > 0:
            lines.append(generate_hold_dwell(hold_time, self.settings.dialect))

        lines.extend(self._generate_passes(trace_pass, num_passes, operation_type, period))

        # Flat lap at full depth: removes the slope the last pass left. The
        # rounded relative moves of the laps can add up a little out, so its
        # first move takes the tool to exactly full depth
        at_end = not closed and (num_passes * laps) % 2 == 1
        lines.extend(generate_flat_lap(
            reverse_trace(segments) if at_end else segments,
            self._segment_feed(params, num_passes), depth))
        lines.append(generate_rapid_move(z=self.settings.safety_height))
        return lines

    def _generate_circle_with_subroutine(
        self,
        circle: Dict[str, float],
        params: ToolParams
    ) -> List[str]:
        """
        Generate a ramp or plunge circle cut whose passes are a subroutine.

        Uses the shop's lead-in type and the default 90° approach angle. The
        first pass is inline when its feed is reduced.

        Args:
            circle: Circle dict with center_x, center_y, diameter, etc.
            params: Cutting parameters

        Returns:
            List of G-code lines for main file
        """
        cx, cy = circle['center_x'], circle['center_y']
        diameter = circle['diameter']
        compensation = circle.get('compensation', 'interior')
        hold_time = circle.get('hold_time', 0)
        cut_radius = calculate_cut_radius(diameter, params.tool_diameter, compensation)
        depth = self._cut_depth(circle)
        num_passes = calculate_num_passes(depth, params.pass_depth or 0.025)
        actual_pass_depth = depth / num_passes
        lead_in_type = self.settings.circle_lead_in_type
        use_ramp = lead_in_type == 'ramp' and self.lead_in_distance

        # First pass inline at reduced feed, if first pass feed reduction is enabled
        use_first_pass_reduction = self.settings.first_pass_feed_factor < 1.0
        arc_factor = self.settings.arc_feed_factor if self.settings.arc_slowdown_enabled else 1.0

        # Subroutine always uses full feed (first pass handled inline if needed)
        sub_key = ('pass', diameter, compensation, hold_time, actual_pass_depth)
        sub_content = generate_circle_pass_subroutine(
            cut_radius, actual_pass_depth, params.plunge_rate, params.feed_rate,
            lead_in_distance=self.lead_in_distance if use_ramp else None,
            lead_in_type=lead_in_type,
            approach_angle=90,
            hold_time=hold_time if not use_first_pass_reduction else 0,  # Dwell in inline first pass
            arc_feed_factor=arc_factor,
            dialect=self.settings.dialect
        )

        if use_ramp:
            # Position at lead-in point (offset radially outward)
            start_x, start_y = calculate_circle_lead_in_point(
                cx, cy, cut_radius, self.lead_in_distance
            )
        else:
            # Position at profile start (3 o'clock)
            start_x, start_y = cx + cut_radius, cy

        lines = [
            generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height),
            *self._to_surface(params),
        ]
        if use_first_pass_reduction:
            lines.extend(self._generate_circle_first_pass_inline(
                params, actual_pass_depth, cut_radius, lead_in_type, hold_time=hold_time
            ))
            if num_passes > 1:
                lines.extend(self._repeat('circular', sub_key, sub_content, num_passes - 1))
        else:
            lines.extend(self._repeat('circular', sub_key, sub_content, num_passes))

        lines.append(generate_rapid_move(z=self.settings.safety_height))
        return lines

    def _generate_circle_first_pass_inline(
        self,
        params: ToolParams,
        pass_depth: float,
        cut_radius: float,
        lead_in_type: str,
        approach_angle: float = 90,
        hold_time: float = 0
    ) -> List[str]:
        """
        Generate inline G-code for the first pass of a ramp or plunge circle cut
        at reduced feed.

        Used when first_pass_feed_factor < 1.0 with subroutines enabled.
        Generates the first pass inline so feed reduction can be applied,
        while remaining passes use the subroutine at full feed.

        Args:
            params: Tool parameters including feed rates
            pass_depth: Depth for this pass
            cut_radius: Radius of toolpath (feature radius - tool radius)
            lead_in_type: 'none' or 'ramp'
            approach_angle: Direction tool approaches from in degrees (0=top, 90=right)
            hold_time: Dwell time in seconds at start (0 = no dwell)

        Returns:
            List of G-code lines for the first pass (no retract at end)
        """
        lines = []
        use_ramp = lead_in_type == 'ramp' and self.lead_in_distance > 0

        # Apply first pass feed reduction with arc slowdown
        first_pass_arc_feed = self._get_adjusted_feed(params.feed_rate, pass_num=0, is_arc=True)

        # Convert user angle to math angle for the ramp direction
        math_angle = _user_angle_to_math_angle(approach_angle)

        # Add dwell if specified (before plunge)
        if hold_time > 0:
            lines.append(generate_hold_dwell(hold_time, self.settings.dialect))

        if use_ramp:
            # Ramp lead-in: start at lead-in point, ramp to profile start
            # Calculate movement from lead-in to profile (opposite of approach direction)
            dx = -self.lead_in_distance * math.cos(math_angle)
            dy = -self.lead_in_distance * math.sin(math_angle)

            lines.append("G91")
            if abs(dy) < 0.0001:
                lines.append(
                    f"G01 X{format_coordinate(dx)} Z{format_coordinate(-pass_depth)} "
                    f"F{format_coordinate(params.plunge_rate, 1)}"
                )
            else:
                lines.append(
                    f"G01 X{format_coordinate(dx)} Y{format_coordinate(dy)} Z{format_coordinate(-pass_depth)} "
                    f"F{format_coordinate(params.plunge_rate, 1)}"
                )
            lines.append("G90")
        else:
            # Vertical plunge
            lines.append("G91")
            lines.append(f"G01 Z{format_coordinate(-pass_depth)} F{format_coordinate(params.plunge_rate, 1)}")
            lines.append("G90")

        # Full circle arc at first-pass-reduced arc feed
        lines.append(generate_circle_lap(cut_radius, first_pass_arc_feed, approach_angle))

        # Lead-out (stay at depth for subroutine to continue)
        if use_ramp:
            # Return to lead-in point at cutting depth
            delta_x = self.lead_in_distance * math.cos(math_angle)
            delta_y = self.lead_in_distance * math.sin(math_angle)
            lines.append("G91")
            # Use base feed rate for lead-out (linear move, not arc)
            first_pass_linear_feed = self._get_adjusted_feed(params.feed_rate, pass_num=0, is_arc=False)
            if abs(delta_y) < 0.0001:
                lines.append(f"G01 X{format_coordinate(delta_x)} F{format_coordinate(first_pass_linear_feed, 1)}")
            else:
                lines.append(f"G01 X{format_coordinate(delta_x)} Y{format_coordinate(delta_y)} F{format_coordinate(first_pass_linear_feed, 1)}")
            lines.append("G90")

        # Note: No retract - stay at depth for subroutine to continue
        return lines

    def generate_hexagonal_gcode(
        self,
        hexagons: List[Dict[str, float]],
        params: ToolParams
    ) -> List[str]:
        """
        Generate G-code for hexagonal cuts.

        Supports three entry types:
        - trace: Down along the hexagon itself (see utils/trace.py)
        - ramp: Linear ramped entry along first edge direction
        - none: Vertical plunge at first vertex

        Args:
            hexagons: List of dicts with center_x, center_y, flat_to_flat, and optional compensation
            params: Cutting parameters

        Returns:
            List of G-code lines for main file
        """
        if not hexagons:
            return []

        lines = []
        pass_depth = params.pass_depth or 0.025

        for hexagon in hexagons:
            before = len(lines)
            config = self._hexagon_to_path_config(hexagon, params)
            if config.lead_in.lead_in_type == 'trace':
                lines.extend(self._generate_trace_cut(
                    config, params, hexagon.get('hold_time', 0), 'hexagonal'))
            elif not self.loops:
                lines.extend(self._generate_path_cut(
                    config, params, hexagon.get('hold_time', 0), 'hexagonal'))
            else:
                # Ramp or plunge, each pass a subroutine. The subroutine uses
                # absolute coordinates for vertices, so each hexagon has its own.
                hold_time = hexagon.get('hold_time', 0)
                depth = self._cut_depth(hexagon)
                num_passes = calculate_num_passes(depth, pass_depth)
                actual_pass_depth = depth / num_passes

                vertices = calculate_compensated_vertices(
                    hexagon['center_x'], hexagon['center_y'], hexagon['flat_to_flat'],
                    params.tool_diameter, hexagon.get('compensation', 'interior')
                )
                lead_in_point = config.lead_in.lead_in_point

                # Check if first pass feed reduction is enabled
                use_first_pass_reduction = self.settings.first_pass_feed_factor < 1.0

                # Subroutine always uses full feed (first pass handled inline if needed)
                sub_content = generate_hexagon_pass_subroutine(
                    vertices, actual_pass_depth, params.plunge_rate, params.feed_rate,
                    lead_in_point=lead_in_point,
                    hold_time=hold_time if not use_first_pass_reduction else 0,  # Dwell in inline first pass
                    dialect=self.settings.dialect
                )
                # Never shared: the key is this hexagon's place in the program
                sub_key = ('own', len(lines))

                # Position tool at start point based on entry type
                start_x, start_y = lead_in_point or vertices[0]
                lines.append(generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height))
                lines.extend(self._to_surface(params))

                if use_first_pass_reduction:
                    # First pass inline at reduced feed, remaining passes via subroutine
                    lines.extend(self._generate_hexagon_first_pass_inline(
                        vertices, params, actual_pass_depth, lead_in_point, hold_time=hold_time
                    ))
                    # Call subroutine for remaining passes (if any)
                    if num_passes > 1:
                        lines.extend(self._repeat('hexagonal', sub_key, sub_content, num_passes - 1))
                else:
                    # All passes via subroutine at full feed
                    lines.extend(self._repeat('hexagonal', sub_key, sub_content, num_passes))

                lines.append(generate_rapid_move(z=self.settings.safety_height))

            self._wrote(Source.of(hexagon), lines[before:])

        return lines

    def _generate_hexagon_first_pass_inline(
        self,
        vertices: List[Tuple[float, float]],
        params: ToolParams,
        pass_depth: float,
        lead_in_point: Optional[Tuple[float, float]],
        hold_time: float = 0
    ) -> List[str]:
        """
        Generate inline G-code for the first pass of a ramp or plunge hexagon
        cut at reduced feed.

        Used when first_pass_feed_factor < 1.0 with subroutines enabled.
        Generates the first pass inline so feed reduction can be applied,
        while remaining passes use the subroutine at full feed.

        Args:
            vertices: List of 6 (x, y) vertex coordinates (absolute)
            params: Tool parameters including feed rates
            pass_depth: Depth for this pass
            lead_in_point: (x, y) lead-in point for ramp entry; None plunges
            hold_time: Dwell time in seconds at start (0 = no dwell)

        Returns:
            List of G-code lines for the first pass (no retract at end)
        """
        lines = []
        profile_start_x, profile_start_y = vertices[0]

        # Apply first pass feed reduction (hexagon profile is linear, not arc)
        first_pass_feed = self._get_adjusted_feed(params.feed_rate, pass_num=0, is_arc=False)

        # Add dwell if specified (before plunge)
        if hold_time > 0:
            lines.append(generate_hold_dwell(hold_time, self.settings.dialect))

        lines.append("G91")
        if lead_in_point is not None:
            # Ramp lead-in: ramp from lead-in point to profile start
            lead_in_x, lead_in_y = lead_in_point
            dx = profile_start_x - lead_in_x
            dy = profile_start_y - lead_in_y
            lines.append(
                f"G01 X{format_coordinate(dx)} Y{format_coordinate(dy)} Z{format_coordinate(-pass_depth)} "
                f"F{format_coordinate(params.plunge_rate, 1)}"
            )
        else:
            # Vertical plunge
            lines.append(f"G01 Z{format_coordinate(-pass_depth)} F{format_coordinate(params.plunge_rate, 1)}")
        lines.append("G90")

        # Cut to each vertex at first-pass-reduced feed (starting from second)
        for i in range(1, len(vertices)):
            x, y = vertices[i]
            lines.append(f"G01 X{format_coordinate(x)} Y{format_coordinate(y)} F{format_coordinate(first_pass_feed, 1)}")

        # Close back to first vertex
        x, y = vertices[0]
        lines.append(f"G01 X{format_coordinate(x)} Y{format_coordinate(y)}")

        if lead_in_point is not None:
            # Return to lead-in point at cutting depth (stay there for the subroutine to continue)
            lead_in_x, lead_in_y = lead_in_point
            lines.append(f"G01 X{format_coordinate(lead_in_x)} Y{format_coordinate(lead_in_y)}")

        # Note: No retract - stay at depth for subroutine to continue
        return lines

    def generate_line_gcode(
        self,
        line_cuts: List[Dict],
        params: ToolParams
    ) -> List[str]:
        """
        Generate G-code for line cuts.

        Args:
            line_cuts: List of line cut dicts with points
            params: Cutting parameters

        Returns:
            List of G-code lines for main file
        """
        lines = []

        for line_cut in line_cuts:
            path = line_cut.get('points', [])
            compensation = line_cut.get('compensation', 'none')
            hold_time = line_cut.get('hold_time', 0)

            if not path:
                continue

            # An arc a few thousandths out is put right; one further out is
            # warned of here, and refused by the checks before a cut
            path = close_path_arcs(path)
            arc_warnings = validate_arc_geometry(path)
            self.warnings.extend(arc_warnings)

            # Apply tool compensation if specified
            if compensation != 'none':
                try:
                    path = compensate_line_path(
                        path, params.tool_diameter, compensation
                    )
                except ValueError as e:
                    self.warnings.append(str(e))
                    continue

            config = self._line_to_path_config(path, params, compensation, line_cut)
            generate_cut = (self._generate_trace_cut if config.lead_in.lead_in_type == 'trace'
                            else self._generate_path_cut)
            lines.extend(self._wrote(
                Source.of(line_cut), generate_cut(config, params, hold_time, 'line')))

        return lines

    def set_lead_in_distance(self, cut_params: Optional[ToolParams]) -> None:
        """Work out how far a ramp lead-in reaches, from the ramp angle and the pass depth."""
        if cut_params and cut_params.pass_depth:
            self.lead_in_distance = calculate_lead_in_distance(
                self.settings.ramp_angle, cut_params.pass_depth
            )
        else:
            self.lead_in_distance = 0.25  # Default fallback

    def plan_cut(
        self,
        shape_type: str,
        shape: Dict,
        params: ToolParams
    ) -> Optional[CutPathConfig]:
        """
        How one cut would be made: where its profile starts and how the tool
        leads in to it. Generates no G-code, so a preview can draw exactly
        what generate() will do. Call set_lead_in_distance() first.

        Args:
            shape_type: 'circle', 'hexagon' or 'line'
            shape: One expanded cut from pattern_expander
            params: Cutting parameters for the tool

        Returns:
            The cut's path configuration, or None for a path that can't be
            cut (no points, or tool compensation fails)
        """
        if shape_type == 'circle':
            return self._circle_to_path_config(shape, params)
        if shape_type == 'hexagon':
            return self._hexagon_to_path_config(shape, params)

        path = shape.get('points', [])
        compensation = shape.get('compensation', 'none')
        if not path:
            return None
        path = close_path_arcs(path)
        if compensation != 'none':
            try:
                path = compensate_line_path(path, params.tool_diameter, compensation)
            except ValueError:
                return None
        return self._line_to_path_config(path, params, compensation, shape)

    def generate(
        self,
        expanded_ops: Dict[str, List],
        drill_params: Optional[ToolParams] = None,
        cut_params: Optional[ToolParams] = None,
        original_operations: Optional[Dict] = None
    ) -> GenerationResult:
        """
        Generate complete G-code for all operations.

        Args:
            expanded_ops: Expanded operations dict from pattern_expander
            drill_params: Parameters for drilling (if drill operations exist)
            cut_params: Parameters for cutting (if cut operations exist)
            original_operations: Original operations dict (for pattern detection)

        Returns:
            GenerationResult with main G-code, subroutines, and warnings
        """
        main_lines = []
        sources: List[Optional[Source]] = []

        def add(lines: List[str], spans: List[Tuple[Optional[Source], int]] = ()) -> None:
            """Put lines into the main program, with what wrote each of them."""
            main_lines.extend(lines)
            wrote = [source for source, count in spans for _ in range(count)]
            # Lines that are not all accounted for are said to have no source:
            # better no operation named than the wrong one
            sources.extend(wrote if len(wrote) == len(lines) else [None] * len(lines))

        self.set_lead_in_distance(cut_params)

        # Determine spindle speed (use drill or cut params)
        spindle_speed = 1000
        if drill_params:
            spindle_speed = drill_params.spindle_speed
        elif cut_params:
            spindle_speed = cut_params.spindle_speed

        # Header
        add(generate_header(
            spindle_speed,
            self.settings.spindle_warmup_seconds,
            self.settings.safety_height,
            self.settings.rapid_clearance
        ))

        # Drilling operations
        if drill_params and expanded_ops.get('drill_points'):
            drill_ops = original_operations.get('drill_holes', []) if original_operations else None
            done = len(self._spans)
            drill_lines = self.generate_drill_gcode(
                expanded_ops['drill_points'], drill_params, drill_ops
            )
            add(drill_lines, self._spans[done:])

        # Circular cuts
        if cut_params and expanded_ops.get('circular_cuts'):
            done = len(self._spans)
            circle_lines = self.generate_circular_gcode(
                expanded_ops['circular_cuts'], cut_params
            )
            add(circle_lines, self._spans[done:])

        # Hexagonal cuts
        if cut_params and expanded_ops.get('hexagonal_cuts'):
            done = len(self._spans)
            hex_lines = self.generate_hexagonal_gcode(
                expanded_ops['hexagonal_cuts'], cut_params
            )
            add(hex_lines, self._spans[done:])

        # Line cuts
        if cut_params and expanded_ops.get('line_cuts'):
            done = len(self._spans)
            line_lines = self.generate_line_gcode(
                expanded_ops['line_cuts'], cut_params
            )
            add(line_lines, self._spans[done:])

        # Footer
        add(generate_footer(self.settings.safety_height))

        return GenerationResult(
            main_gcode='\n'.join(main_lines),
            subroutines=self.subroutines,
            project_name=self.project_name,
            warnings=self.warnings,
            dialect=self.settings.dialect,
            sources=sources
        )
