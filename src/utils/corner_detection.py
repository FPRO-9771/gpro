"""Corner detection and feed rate reduction utilities.

Implements corner slowdown to reduce stress on end mills when cutting
sharp direction changes. Sharp corners require reduced feed to prevent
tool deflection and improve cut quality.
"""
import math
from typing import List, Tuple, Optional, Dict

from .arc_utils import calculate_arc_direction
from .trace import TraceSegment

_TOLERANCE = 1e-6


def calculate_segment_angle(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float]
) -> float:
    """
    Calculate the angle (in degrees) between two consecutive line segments.

    The angle is measured at p2, between vectors (p1->p2) and (p2->p3).
    Returns the deviation from straight (180° = straight line, 90° = right angle).

    Args:
        p1: Start point of first segment (x, y)
        p2: Shared point (corner location) (x, y)
        p3: End point of second segment (x, y)

    Returns:
        Angle in degrees (0-180). 180 = straight, 90 = right angle, 60 = sharp turn
    """
    # Vector from p1 to p2
    v1x = p2[0] - p1[0]
    v1y = p2[1] - p1[1]

    # Vector from p2 to p3
    v2x = p3[0] - p2[0]
    v2y = p3[1] - p2[1]

    # Calculate magnitudes
    mag1 = math.sqrt(v1x * v1x + v1y * v1y)
    mag2 = math.sqrt(v2x * v2x + v2y * v2y)

    if mag1 < 0.0001 or mag2 < 0.0001:
        return 180.0  # Degenerate case - treat as straight

    # Dot product gives cos(angle)
    dot = v1x * v2x + v1y * v2y
    cos_angle = dot / (mag1 * mag2)

    # Clamp to valid range for acos
    cos_angle = max(-1.0, min(1.0, cos_angle))

    # Convert to degrees
    angle = math.degrees(math.acos(cos_angle))

    return angle


def get_arc_tangent_at_point(
    center: Tuple[float, float],
    point: Tuple[float, float],
    direction: str
) -> Tuple[float, float]:
    """
    Get the tangent direction at a point on an arc.

    The tangent is perpendicular to the radius at that point.
    Direction determines which way the tangent points (CW vs CCW travel).

    Args:
        center: Arc center (x, y)
        point: Point on the arc (x, y)
        direction: 'G02' for CW, 'G03' for CCW

    Returns:
        Unit tangent vector (dx, dy)
    """
    # Radius vector from center to point
    rx = point[0] - center[0]
    ry = point[1] - center[1]

    # Tangent is perpendicular to radius
    # For CCW (G03): tangent = (-ry, rx) (90° counter-clockwise from radius)
    # For CW (G02): tangent = (ry, -rx) (90° clockwise from radius)
    if direction == 'G03':
        tx, ty = -ry, rx
    else:  # G02
        tx, ty = ry, -rx

    # Normalize
    mag = math.sqrt(tx * tx + ty * ty)
    if mag < 0.0001:
        return (1.0, 0.0)  # Default direction

    return (tx / mag, ty / mag)


def calculate_direction_vector(
    p1: Tuple[float, float],
    p2: Tuple[float, float]
) -> Tuple[float, float]:
    """
    Calculate unit direction vector from p1 to p2.

    Args:
        p1: Start point (x, y)
        p2: End point (x, y)

    Returns:
        Unit direction vector (dx, dy)
    """
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]

    mag = math.sqrt(dx * dx + dy * dy)
    if mag < 0.0001:
        return (1.0, 0.0)  # Default direction

    return (dx / mag, dy / mag)


def angle_between_vectors(
    v1: Tuple[float, float],
    v2: Tuple[float, float]
) -> float:
    """
    Calculate angle between two direction vectors in degrees.

    Args:
        v1: First unit vector (dx, dy)
        v2: Second unit vector (dx, dy)

    Returns:
        Angle in degrees (0-180)
    """
    dot = v1[0] * v2[0] + v1[1] * v2[1]
    dot = max(-1.0, min(1.0, dot))
    return math.degrees(math.acos(dot))


def identify_corners(
    path: List[Dict],
    angle_threshold: float = 120.0
) -> List[Dict]:
    """
    Identify sharp corners in a line path.

    A corner's angle is the angle between the two segments that meet at it:
    180 where the path goes straight on, 90 at a right angle, 0 where it
    doubles back. A corner is sharp when its angle is below the threshold.

    Args:
        path: List of path points with 'x', 'y', 'line_type', and optional arc data
        angle_threshold: Maximum angle (degrees) to consider "sharp" (default 120)

    Returns:
        List of corner dicts with: index, x, y, angle, incoming_direction, outgoing_direction
    """
    if len(path) < 3:
        return []

    corners = []

    for i in range(1, len(path) - 1):
        prev_point = path[i - 1]
        curr_point = path[i]
        next_point = path[i + 1]

        p1 = (prev_point.get('x', 0), prev_point.get('y', 0))
        p2 = (curr_point.get('x', 0), curr_point.get('y', 0))
        p3 = (next_point.get('x', 0), next_point.get('y', 0))

        # Get incoming direction
        curr_type = curr_point.get('line_type', 'straight')
        if curr_type == 'arc' and 'arc_center_x' in curr_point:
            # Incoming is an arc - use tangent at endpoint
            center = (curr_point['arc_center_x'], curr_point['arc_center_y'])
            arc_dir = calculate_arc_direction(p1, p2, center, curr_point.get('arc_direction'))
            incoming = get_arc_tangent_at_point(center, p2, arc_dir)
        else:
            # Incoming is a line - direction from p1 to p2
            incoming = calculate_direction_vector(p1, p2)

        # Get outgoing direction
        next_type = next_point.get('line_type', 'straight')
        if next_type == 'arc' and 'arc_center_x' in next_point:
            # Outgoing is an arc - use tangent at start point
            center = (next_point['arc_center_x'], next_point['arc_center_y'])
            arc_dir = calculate_arc_direction(p2, p3, center, next_point.get('arc_direction'))
            outgoing = get_arc_tangent_at_point(center, p2, arc_dir)
        else:
            # Outgoing is a line - direction from p2 to p3
            outgoing = calculate_direction_vector(p2, p3)

        # The corner's angle: 180 less how far the direction turns
        angle = 180.0 - angle_between_vectors(incoming, outgoing)

        if angle < angle_threshold:
            corners.append({
                'index': i,
                'x': p2[0],
                'y': p2[1],
                'angle': angle,
                'incoming': incoming,
                'outgoing': outgoing
            })

    return corners


def calculate_corner_feed_factor(angle: float) -> float:
    """
    Calculate feed rate factor based on corner angle.

    Sharper angles require more aggressive feed reduction to prevent
    tool stress and maintain cut quality.

    Angle ranges:
    - 90-120°: Mild corner, 75% feed
    - 60-90°: Moderate corner, 50% feed
    - 30-60°: Sharp corner, 40% feed
    - <30°: Very sharp, 30% feed

    Args:
        angle: Corner angle in degrees (0 = full reversal, 180 = straight)

    Returns:
        Feed rate factor (0.0 to 1.0)
    """
    if angle >= 120:
        return 1.0  # Not a corner, full feed
    elif angle >= 90:
        return 0.75
    elif angle >= 60:
        return 0.50
    elif angle >= 30:
        return 0.40
    else:
        return 0.30


def _path_segment(start: Dict, end: Dict) -> TraceSegment:
    """The move from one path point to the next, with any arc resolved."""
    start_xy = (start.get('x', 0), start.get('y', 0))
    end_xy = (end.get('x', 0), end.get('y', 0))
    if end.get('line_type') != 'arc' or 'arc_center_x' not in end:
        return TraceSegment(start_xy, end_xy)
    center = (end['arc_center_x'], end['arc_center_y'])
    return TraceSegment(
        start_xy, end_xy, center=center,
        direction=calculate_arc_direction(start_xy, end_xy, center, end.get('arc_direction'))
    )


def generate_corner_slowdown_points(
    path: List[Dict],
    angle_threshold: float = 120.0,
    approach_distance: float = 0.05
) -> List[Dict]:
    """
    Split a path around its sharp corners, so that only the stretch next to
    a corner is cut slowly.

    Every point of the result has a 'corner_feed_factor' for the move that
    ends at it: how sharp the corner is (see calculate_corner_feed_factor)
    for the last `approach_distance` into a corner and the first
    `approach_distance` out of it, and 1.0 everywhere else. A move too short
    to hold its slow stretches and anything between them is slow throughout.

    The factor is the corner's severity only. The shop's corner feed factor
    is applied with it by CornerSlowdownAdjuster.

    Args:
        path: Original path points
        angle_threshold: Angle below which corners need slowdown
        approach_distance: How far either side of a corner is cut slowly

    Returns:
        New path with points inserted either side of each corner. An arc is
        split into arcs about the same centre.
    """
    if not path:
        return []

    severity = {
        corner['index']: calculate_corner_feed_factor(corner['angle'])
        for corner in identify_corners(path, angle_threshold)
    }

    result = [{**path[0], 'corner_feed_factor': 1.0}]
    for index in range(1, len(path)):
        end = path[index]
        leaving, entering = severity.get(index - 1), severity.get(index)
        slow = [factor for factor in (leaving, entering) if factor is not None]
        segment = _path_segment(path[index - 1], end)

        if not slow:
            result.append({**end, 'corner_feed_factor': 1.0})
            continue
        if segment.length <= approach_distance * len(slow) + _TOLERANCE:
            result.append({**end, 'corner_feed_factor': min(slow)})
            continue

        if segment.is_arc:
            # Each piece turns the way the whole arc does
            end = {**end, 'arc_direction': 'cw' if segment.direction == 'G02' else 'ccw'}

        def piece(distance: float, factor: float) -> Dict:
            x, y = segment.point_at(distance)
            return {**end, 'x': x, 'y': y, 'corner_feed_factor': factor}

        if leaving is not None:
            result.append(piece(approach_distance, leaving))
        if entering is not None:
            result.append(piece(segment.length - approach_distance, 1.0))
        result.append({**end, 'corner_feed_factor': 1.0 if entering is None else entering})

    return result


def get_corner_adjusted_feed(
    base_feed: float,
    point: Dict,
    corner_slowdown_enabled: bool = True,
    corner_feed_factor: float = 0.5
) -> float:
    """
    Get the feed rate for a path point, adjusted for corner slowdown.

    Args:
        base_feed: Base cutting feed rate
        point: Path point dict (may contain 'corner_feed_factor')
        corner_slowdown_enabled: Whether corner slowdown is active
        corner_feed_factor: Global corner feed factor from settings

    Returns:
        Adjusted feed rate
    """
    if not corner_slowdown_enabled:
        return base_feed

    point_factor = point.get('corner_feed_factor', 1.0)

    # Apply both the global corner factor and the point-specific factor
    if point_factor < 1.0:
        # This is a corner point
        return base_feed * corner_feed_factor * point_factor
    else:
        return base_feed
