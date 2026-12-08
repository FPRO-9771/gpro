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
from dataclasses import dataclass

from .hexagon_generator import calculate_compensated_vertices
from .utils.multipass import calculate_num_passes, calculate_pass_depths, iter_passes
from .utils.tool_compensation import calculate_cut_radius, compensate_line_path
from .utils.gcode_format import (
    format_coordinate,
    generate_header,
    generate_footer,
    generate_rapid_move,
    generate_linear_move,
    generate_arc_move,
    generate_subroutine_call,
    sanitize_project_name
)
from .utils.arc_utils import calculate_arc_direction, calculate_ij_offsets
from .utils.subroutine_generator import (
    get_next_subroutine_number,
    build_subroutine_path,
    generate_peck_drill_subroutine,
    generate_circle_pass_subroutine,
    generate_hexagon_pass_subroutine,
    generate_line_path_subroutine,
    generate_subroutine_file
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
        # Default lead-in distance (will be recalculated in generate() based on pass_depth)
        self.lead_in_distance = 0.25
        # Safety coordinator for feed rate adjustments
        self.safety_coordinator = create_safety_coordinator(settings)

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

    def _generate_move_from_path(
        self,
        move: PathMove,
        current_pos: Tuple[float, float],
        feed: float
    ) -> str:
        """
        Generate G-code for a single path move.

        Args:
            move: PathMove object describing the move
            current_pos: Current (x, y) position
            feed: Feed rate for this move

        Returns:
            G-code command string
        """
        if move.move_type == 'full_circle':
            # Full circle using I/J offsets
            return (
                f"G02 I{format_coordinate(move.i_offset)} J{format_coordinate(move.j_offset)} "
                f"F{format_coordinate(feed, 1)}"
            )
        elif move.move_type == 'arc':
            # Arc move with center point
            arc_cx = move.arc_center_x if move.arc_center_x is not None else move.x
            arc_cy = move.arc_center_y if move.arc_center_y is not None else move.y
            direction = move.arc_direction
            if direction is None:
                direction = calculate_arc_direction(
                    current_pos, (move.x, move.y), (arc_cx, arc_cy)
                )
            i, j = calculate_ij_offsets(current_pos, (arc_cx, arc_cy))
            return (
                f"{direction} X{format_coordinate(move.x)} Y{format_coordinate(move.y)} "
                f"I{format_coordinate(i)} J{format_coordinate(j)} "
                f"F{format_coordinate(feed, 1)}"
            )
        else:
            # Linear move
            return generate_linear_move(x=move.x, y=move.y, feed=feed)

    def _generate_path_cut(
        self,
        config: CutPathConfig,
        params: ToolParams
    ) -> List[str]:
        """
        Generate G-code for a ramp or plunge cut using unified logic.

        This method handles all shape types (circle, hexagon, line) using a
        common path representation. It manages:
        - Multi-pass iteration with depth accumulation
        - Lead-in handling (ramp, none); a trace is _generate_trace_cut
        - Feed rate adjustments (first pass, corners, arcs)
        - Safety height movements

        Args:
            config: Complete path configuration including moves and lead-in
            params: Tool-specific cutting parameters

        Returns:
            List of G-code lines
        """
        lines = []
        pass_depth = params.pass_depth or 0.025
        lead_in = config.lead_in

        # Determine starting position based on lead-in type
        if lead_in.lead_in_type == 'ramp' and lead_in.lead_in_point:
            start_x, start_y = lead_in.lead_in_point
        else:
            start_x, start_y = config.profile_start

        # Rapid to start position
        lines.append(generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height))
        lines.append(generate_rapid_move(z=0))

        # Multi-pass cutting
        for pass_num, current_depth, actual_pass_depth in iter_passes(
                config.depth or self.material_depth, pass_depth):
            current_feed = self._get_adjusted_feed(params.feed_rate, pass_num)

            # Execute lead-in based on type
            if lead_in.lead_in_type == 'ramp' and lead_in.lead_in_point:
                # Ramp from lead-in to profile start while descending
                profile_x, profile_y = config.profile_start
                lines.append(
                    f"G01 X{format_coordinate(profile_x)} Y{format_coordinate(profile_y)} "
                    f"Z{format_coordinate(-current_depth)} F{format_coordinate(params.plunge_rate, 1)}"
                )
            else:
                # Vertical plunge
                lines.append(generate_linear_move(z=-current_depth, feed=params.plunge_rate))

            # Execute path moves
            current_x, current_y = config.profile_start
            for move in config.moves:
                # Apply corner slowdown if configured
                move_feed = current_feed
                if config.apply_corner_slowdown and move.corner_feed_factor < 1.0:
                    move_feed = self._get_adjusted_feed(
                        params.feed_rate, pass_num,
                        is_arc=(move.move_type == 'arc'),
                        corner_factor=move.corner_feed_factor
                    )
                elif move.move_type == 'arc':
                    move_feed = self._get_adjusted_feed(
                        params.feed_rate, pass_num, is_arc=True
                    )

                lines.append(self._generate_move_from_path(move, (current_x, current_y), move_feed))
                current_x, current_y = move.x, move.y

            # Lead-out for closed paths
            if config.is_closed and lead_in.lead_in_type == 'ramp' and lead_in.lead_in_point:
                # Return to lead-in point
                lead_x, lead_y = lead_in.lead_in_point
                lines.append(
                    f"G01 X{format_coordinate(lead_x)} Y{format_coordinate(lead_y)} "
                    f"F{format_coordinate(current_feed, 1)}"
                )

        # Retract to safety height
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
            processed_path = generate_corner_slowdown_points(
                path,
                angle_threshold=120.0,
                base_feed_factor=self.settings.corner_feed_factor
            )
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
            self.settings.supports_subroutines and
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
                drill_points, params, pecks
            ))

        return lines

    def _generate_drill_inline(
        self,
        points: List[Tuple[float, float]],
        params: ToolParams,
        pecks: List[float]
    ) -> List[str]:
        """Generate inline (no subroutine) drilling G-code."""
        lines = []

        for x, y in points:
            # Move to position
            lines.append(generate_rapid_move(x=x, y=y, z=self.settings.travel_height))
            lines.append(generate_rapid_move(z=0))

            # Peck drill cycle
            for peck_depth in pecks:
                lines.append(generate_linear_move(z=-peck_depth, feed=params.plunge_rate))
                lines.append(generate_rapid_move(z=self.settings.safety_height))
                if peck_depth < pecks[-1]:  # Not the last peck
                    lines.append(generate_rapid_move(z=0))

        return lines

    def _generate_drill_with_subroutines(
        self,
        points: List[Tuple[float, float]],
        params: ToolParams,
        pecks: List[float],
        operations: List[Dict]
    ) -> List[str]:
        """Generate subroutine-based drilling G-code."""
        lines = []

        # Group points by pattern for efficient subroutine use
        for op in operations:
            op_type = op.get('type', 'single')

            if op_type == 'single':
                # Single holes inline
                x, y = op['x'], op['y']
                lines.append(generate_rapid_move(x=x, y=y, z=self.settings.travel_height))
                lines.append(generate_rapid_move(z=0))
                for peck_depth in pecks:
                    lines.append(generate_linear_move(z=-peck_depth, feed=params.plunge_rate))
                    lines.append(generate_rapid_move(z=self.settings.safety_height))
                    if peck_depth < pecks[-1]:
                        lines.append(generate_rapid_move(z=0))

            elif op_type == 'pattern_linear':
                # Linear pattern uses subroutine
                sub_num = get_next_subroutine_number('drill', self.used_subroutine_numbers)
                self.used_subroutine_numbers.append(sub_num)

                sub_content = generate_peck_drill_subroutine(
                    pecks, params.plunge_rate, self.settings.travel_height,
                    op['axis'], op['spacing']
                )
                self.subroutines[sub_num] = sub_content

                # Position at start and call subroutine
                lines.append(generate_rapid_move(
                    x=op['start_x'], y=op['start_y'], z=self.settings.travel_height
                ))
                sub_path = build_subroutine_path(
                    self.settings.gcode_base_path, self.project_name, sub_num
                )
                lines.append(generate_subroutine_call(sub_path, op['count']))

            elif op_type == 'pattern_grid':
                # Grid pattern: subroutine for rows, loop through columns
                sub_num = get_next_subroutine_number('drill', self.used_subroutine_numbers)
                self.used_subroutine_numbers.append(sub_num)

                sub_content = generate_peck_drill_subroutine(
                    pecks, params.plunge_rate, self.settings.travel_height,
                    'x', op['x_spacing']
                )
                self.subroutines[sub_num] = sub_content

                sub_path = build_subroutine_path(
                    self.settings.gcode_base_path, self.project_name, sub_num
                )

                # Call subroutine for each row
                for row in range(op['y_count']):
                    y_pos = op['start_y'] + row * op['y_spacing']
                    lines.append(generate_rapid_move(
                        x=op['start_x'], y=y_pos, z=self.settings.travel_height
                    ))
                    lines.append(generate_subroutine_call(sub_path, op['x_count']))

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
            lines.extend(self._generate_circle(circle, params))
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
        if circle.get('lead_in_mode') == 'manual' or not self.settings.supports_subroutines:
            return self._generate_path_cut(config, params)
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
        lap at full depth finishes the cut. A closed path is lapped round and
        round. An open path is traced there and back, so with an odd number
        of laps per pass the passes alternate between its two ends.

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
        laps = calculate_trace_laps(trace_length(segments), pass_depth, self.settings.ramp_angle)
        # Passes repeat exactly, unless an open path ends each pass at its other end
        period = 1 if closed or laps % 2 == 0 else 2

        def feed_for(pass_num: int):
            return lambda segment: self._get_adjusted_feed(
                params.feed_rate, pass_num,
                is_arc=segment.is_arc, corner_factor=segment.corner_feed_factor
            )

        def trace_pass(pass_num: int) -> List[str]:
            return generate_trace_pass(
                segments, pass_depth, laps, feed_for(pass_num), params.plunge_rate,
                closed=closed, from_end=(pass_num * laps) % 2 == 1
            )

        start_x, start_y = config.profile_start
        lines = [
            generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height),
            generate_rapid_move(z=0),
        ]
        if hold_time > 0:
            lines.append(f"G04 P{int(hold_time * 1000)}")

        done = 0
        if trace_pass(0) != trace_pass(period):
            # The first pass is cut slower, so it can't come from the subroutine
            lines.extend(trace_pass(0))
            done = 1
        calls = (num_passes - done) // period
        if calls and self.settings.supports_subroutines:
            repeated = [line for pass_num in range(done, done + period) for line in trace_pass(pass_num)]
            sub_path = self._shared_subroutine(
                operation_type, tuple(repeated), generate_subroutine_file(repeated))
            lines.append(generate_subroutine_call(sub_path, calls))
            done += calls * period
        for pass_num in range(done, num_passes):
            lines.extend(trace_pass(pass_num))

        # Flat lap at full depth: removes the slope the last pass left
        at_end = not closed and (num_passes * laps) % 2 == 1
        lines.extend(generate_flat_lap(
            reverse_trace(segments) if at_end else segments, feed_for(num_passes)))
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
        sub_path = self._shared_subroutine(
            'circular',
            ('pass', diameter, compensation, hold_time, actual_pass_depth),
            generate_circle_pass_subroutine(
                cut_radius, actual_pass_depth, params.plunge_rate, params.feed_rate,
                lead_in_distance=self.lead_in_distance if use_ramp else None,
                lead_in_type=lead_in_type,
                approach_angle=90,
                hold_time=hold_time if not use_first_pass_reduction else 0,  # Dwell in inline first pass
                arc_feed_factor=arc_factor
            )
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
            generate_rapid_move(z=0),
        ]
        if use_first_pass_reduction:
            lines.extend(self._generate_circle_first_pass_inline(
                params, actual_pass_depth, cut_radius, lead_in_type, hold_time=hold_time
            ))
            if num_passes > 1:
                lines.append(generate_subroutine_call(sub_path, num_passes - 1))
        else:
            lines.append(generate_subroutine_call(sub_path, num_passes))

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
            hold_time_ms = int(hold_time * 1000)
            lines.append(f"G04 P{hold_time_ms}")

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
            config = self._hexagon_to_path_config(hexagon, params)
            if config.lead_in.lead_in_type == 'trace':
                lines.extend(self._generate_trace_cut(
                    config, params, hexagon.get('hold_time', 0), 'hexagonal'))
            elif not self.settings.supports_subroutines:
                lines.extend(self._generate_path_cut(config, params))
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

                sub_num = get_next_subroutine_number('hexagonal', self.used_subroutine_numbers)
                self.used_subroutine_numbers.append(sub_num)

                # Subroutine always uses full feed (first pass handled inline if needed)
                sub_content = generate_hexagon_pass_subroutine(
                    vertices, actual_pass_depth, params.plunge_rate, params.feed_rate,
                    lead_in_point=lead_in_point,
                    hold_time=hold_time if not use_first_pass_reduction else 0  # Dwell in inline first pass
                )
                self.subroutines[sub_num] = sub_content

                sub_path = build_subroutine_path(
                    self.settings.gcode_base_path, self.project_name, sub_num
                )

                # Position tool at start point based on entry type
                start_x, start_y = lead_in_point or vertices[0]
                lines.append(generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height))
                lines.append(generate_rapid_move(z=0))

                if use_first_pass_reduction:
                    # First pass inline at reduced feed, remaining passes via subroutine
                    lines.extend(self._generate_hexagon_first_pass_inline(
                        vertices, params, actual_pass_depth, lead_in_point, hold_time=hold_time
                    ))
                    # Call subroutine for remaining passes (if any)
                    if num_passes > 1:
                        lines.append(generate_subroutine_call(sub_path, num_passes - 1))
                else:
                    # All passes via subroutine at full feed
                    lines.append(generate_subroutine_call(sub_path, num_passes))

                lines.append(generate_rapid_move(z=self.settings.safety_height))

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
            hold_time_ms = int(hold_time * 1000)
            lines.append(f"G04 P{hold_time_ms}")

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

    def _generate_line_first_pass_inline(
        self,
        path: List[Dict],
        params: ToolParams,
        pass_depth: float,
        lead_in_point: Optional[Tuple[float, float]],
        hold_time: float = 0
    ) -> List[str]:
        """
        Generate inline G-code for the first pass of a line cut at reduced feed.

        Used when first_pass_feed_factor < 1.0 with subroutines enabled.
        Generates the first pass inline so feed reduction can be applied,
        while remaining passes use the subroutine at full feed.

        Args:
            path: List of path points with 'x', 'y', 'line_type', and arc data
            params: Tool parameters including feed rates
            pass_depth: Depth for this pass
            lead_in_point: Optional (x, y) lead-in point for ramped entry
            hold_time: Dwell time in seconds at start (0 = no dwell)

        Returns:
            List of G-code lines for the first pass (no retract at end)
        """
        lines = []
        profile_start_x = path[0].get('x', 0)
        profile_start_y = path[0].get('y', 0)

        # Apply first pass feed reduction
        reduced_feed = self._get_adjusted_feed(params.feed_rate, pass_num=0)

        # Add dwell if specified (before plunge)
        if hold_time > 0:
            hold_time_ms = int(hold_time * 1000)
            lines.append(f"G04 P{hold_time_ms}")

        # Entry: ramp or plunge to first pass depth
        if lead_in_point is not None:
            # Ramp from lead-in to profile start while descending
            lines.append(
                f"G01 X{format_coordinate(profile_start_x)} Y{format_coordinate(profile_start_y)} "
                f"Z{format_coordinate(-pass_depth)} F{format_coordinate(params.plunge_rate, 1)}"
            )
        else:
            # Vertical plunge
            lines.append(generate_linear_move(z=-pass_depth, feed=params.plunge_rate))

        # Track current position for arc calculations
        current_x = profile_start_x
        current_y = profile_start_y

        # Process each point after the start
        for point in path[1:]:
            x = point.get('x', 0)
            y = point.get('y', 0)
            line_type = point.get('line_type', 'straight')

            if line_type == 'arc':
                arc_center_x = point.get('arc_center_x', x)
                arc_center_y = point.get('arc_center_y', y)
                arc_dir_hint = point.get('arc_direction')

                i_offset = arc_center_x - current_x
                j_offset = arc_center_y - current_y

                direction = calculate_arc_direction(
                    (current_x, current_y),
                    (x, y),
                    (arc_center_x, arc_center_y),
                    arc_dir_hint
                )

                lines.append(
                    f"{direction} X{format_coordinate(x)} Y{format_coordinate(y)} "
                    f"I{format_coordinate(i_offset)} J{format_coordinate(j_offset)} "
                    f"F{format_coordinate(reduced_feed, 1)}"
                )
            else:
                lines.append(
                    f"G01 X{format_coordinate(x)} Y{format_coordinate(y)} "
                    f"F{format_coordinate(reduced_feed, 1)}"
                )

            current_x = x
            current_y = y

        # For closed paths with lead-in, return to lead-in point
        if lead_in_point is not None and is_closed_path(path):
            lead_in_x, lead_in_y = lead_in_point
            lines.append(
                f"G01 X{format_coordinate(lead_in_x)} Y{format_coordinate(lead_in_y)} "
                f"F{format_coordinate(reduced_feed, 1)}"
            )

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
        if not line_cuts:
            return []

        lines = []
        pass_depth = params.pass_depth or 0.025

        # Global lead-in setting (fallback for auto mode)
        global_use_lead_in = self.settings.line_lead_in_type == 'ramp' and self.lead_in_distance > 0

        for line_cut in line_cuts:
            path = line_cut.get('points', [])
            compensation = line_cut.get('compensation', 'none')
            hold_time = line_cut.get('hold_time', 0)
            depth = self._cut_depth(line_cut)
            num_passes = calculate_num_passes(depth, pass_depth)
            actual_pass_depth = depth / num_passes

            if not path:
                continue

            # Validate arc geometry before compensation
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
            if config.lead_in.lead_in_type == 'trace':
                lines.extend(self._generate_trace_cut(config, params, hold_time, 'line'))
                continue

            # Determine lead-in settings (per-operation or global)
            lead_in_mode = line_cut.get('lead_in_mode', 'auto')
            if lead_in_mode == 'manual':
                op_lead_in_type = line_cut.get('lead_in_type', 'ramp')
                approach_angle = line_cut.get('lead_in_approach_angle', 90)
                use_lead_in = op_lead_in_type == 'ramp' and self.lead_in_distance > 0
            else:
                approach_angle = None  # Use automatic direction for auto mode
                use_lead_in = global_use_lead_in

            # Calculate lead-in point if enabled
            lead_in_point = None
            if use_lead_in:
                lead_in_point = calculate_line_lead_in_point(
                    path, self.lead_in_distance, compensation, approach_angle
                )

            if self.settings.supports_subroutines:
                # Check if first pass feed reduction is enabled
                use_first_pass_reduction = self.settings.first_pass_feed_factor < 1.0

                sub_num = get_next_subroutine_number('line', self.used_subroutine_numbers)
                self.used_subroutine_numbers.append(sub_num)

                # Subroutine always uses full feed (first pass handled inline if needed)
                sub_content = generate_line_path_subroutine(
                    path, actual_pass_depth, params.plunge_rate, params.feed_rate,
                    lead_in_point=lead_in_point,
                    hold_time=hold_time if not use_first_pass_reduction else 0  # Dwell in inline first pass
                )
                self.subroutines[sub_num] = sub_content

                sub_path = build_subroutine_path(
                    self.settings.gcode_base_path, self.project_name, sub_num
                )

                # Rapid to start position
                if use_lead_in:
                    lines.append(generate_rapid_move(x=lead_in_point[0], y=lead_in_point[1], z=self.settings.travel_height))
                else:
                    start_x = path[0].get('x', 0)
                    start_y = path[0].get('y', 0)
                    lines.append(generate_rapid_move(x=start_x, y=start_y, z=self.settings.travel_height))

                lines.append(generate_rapid_move(z=0))

                if use_first_pass_reduction:
                    # First pass inline at reduced feed, remaining passes via subroutine
                    lines.extend(self._generate_line_first_pass_inline(
                        path, params, actual_pass_depth, lead_in_point, hold_time
                    ))
                    # Call subroutine for remaining passes (if any)
                    if num_passes > 1:
                        lines.append(generate_subroutine_call(sub_path, num_passes - 1))
                else:
                    # All passes via subroutine at full feed
                    lines.append(generate_subroutine_call(sub_path, num_passes))

                lines.append(generate_rapid_move(z=self.settings.safety_height))
            else:
                lines.extend(self._generate_path_cut(config, params))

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

        self.set_lead_in_distance(cut_params)

        # Determine spindle speed (use drill or cut params)
        spindle_speed = 1000
        if drill_params:
            spindle_speed = drill_params.spindle_speed
        elif cut_params:
            spindle_speed = cut_params.spindle_speed

        # Header
        main_lines.extend(generate_header(
            spindle_speed,
            self.settings.spindle_warmup_seconds,
            self.settings.safety_height
        ))

        # Drilling operations
        if drill_params and expanded_ops.get('drill_points'):
            drill_ops = original_operations.get('drill_holes', []) if original_operations else None
            drill_lines = self.generate_drill_gcode(
                expanded_ops['drill_points'], drill_params, drill_ops
            )
            main_lines.extend(drill_lines)

        # Circular cuts
        if cut_params and expanded_ops.get('circular_cuts'):
            circle_lines = self.generate_circular_gcode(
                expanded_ops['circular_cuts'], cut_params
            )
            main_lines.extend(circle_lines)

        # Hexagonal cuts
        if cut_params and expanded_ops.get('hexagonal_cuts'):
            hex_lines = self.generate_hexagonal_gcode(
                expanded_ops['hexagonal_cuts'], cut_params
            )
            main_lines.extend(hex_lines)

        # Line cuts
        if cut_params and expanded_ops.get('line_cuts'):
            line_lines = self.generate_line_gcode(
                expanded_ops['line_cuts'], cut_params
            )
            main_lines.extend(line_lines)

        # Footer
        main_lines.extend(generate_footer(self.settings.safety_height))

        return GenerationResult(
            main_gcode='\n'.join(main_lines),
            subroutines=self.subroutines,
            project_name=self.project_name,
            warnings=self.warnings
        )
