"""Arc direction, centre and offset calculation utilities."""
import math
from typing import Tuple, Optional

Point = Tuple[float, float]
# A radius this much short of half the distance between an arc's ends is a half circle
_RADIUS_TOLERANCE = 1e-6


def smallest_arc_radius(start: Point, end: Point) -> float:
    """The smallest radius an arc between two points can have (a half circle), rounded up to 4 places."""
    return math.ceil(math.dist(start, end) / 2 * 10000 - 1e-6) / 10000


def arc_center_from_radius(start: Point, end: Point, radius: float,
                           direction: str, long_way: bool = False) -> Point:
    """
    The centre of an arc given by its radius.

    Two circles of one radius pass through two points, and each is cut by the
    points into a short arc and a long one. The direction of travel and
    ``long_way`` pick one of the four.

    Args:
        start, end: The ends of the arc (x, y)
        radius: Radius of the arc
        direction: 'cw' or 'ccw', the way the tool travels
        long_way: True for the arc that is more than half a circle

    Raises:
        ValueError: If no such arc exists; the message says why
    """
    chord = math.dist(start, end)
    if chord < 1e-9:
        raise ValueError('it starts and ends in the same place')
    half = chord / 2
    if radius < half - _RADIUS_TOLERANCE:
        raise ValueError(f'its radius must be at least {smallest_arc_radius(start, end):g}", '
                         'half the distance between its ends')
    height = math.sqrt(max(radius * radius - half * half, 0.0))
    # Travelling counter-clockwise the short way, the centre is on the left
    side = 1 if (direction == 'ccw') != long_way else -1
    along_x, along_y = (end[0] - start[0]) / chord, (end[1] - start[1]) / chord
    return (
        (start[0] + end[0]) / 2 - along_y * height * side,
        (start[1] + end[1]) / 2 + along_x * height * side,
    )


def arc_as_radius(start: Point, end: Point, center: Point, direction: Optional[str] = None,
                  tolerance: float = 0.001) -> Optional[Tuple[float, str, bool]]:
    """
    An arc given by its centre, as (radius, direction, long_way): what
    arc_center_from_radius takes.

    Args:
        direction: 'cw' or 'ccw'. None works it out as calculate_arc_direction does.
        tolerance: How much further one end may be from the centre than the other

    Returns:
        None if the centre is not the same distance from both ends, if the
        arc starts and ends in the same place (a full circle), or if it is a
        half circle with no direction (which way it goes is not known)
    """
    from_start, from_end = math.dist(start, center), math.dist(end, center)
    if abs(from_start - from_end) > tolerance or math.dist(start, end) < 1e-9:
        return None
    cross = (end[0] - start[0]) * (center[1] - start[1]) - (end[1] - start[1]) * (center[0] - start[0])
    half_circle = abs(cross) <= 1e-9
    if half_circle and not direction:
        return None
    way = 'ccw' if calculate_arc_direction(start, end, center, direction) == 'G03' else 'cw'
    long_way = not half_circle and (cross > 0) != (way == 'ccw')
    radius = max((from_start + from_end) / 2, math.dist(start, end) / 2)
    return radius, way, long_way


def calculate_arc_direction(
    current: Tuple[float, float],
    destination: Tuple[float, float],
    center: Tuple[float, float],
    direction_hint: Optional[str] = None
) -> str:
    """
    Determine arc direction (G02 CW or G03 CCW) using cross product.

    Args:
        current: Current position (x, y)
        destination: Destination position (x, y)
        center: Arc center (x, y)
        direction_hint: Optional explicit direction ('cw' or 'ccw').
                       If provided, overrides the automatic calculation.
                       Useful for semicircles where cross product is 0.

    Returns:
        "G02" for clockwise, "G03" for counter-clockwise
    """
    # If explicit direction is provided, use it
    if direction_hint:
        hint_lower = direction_hint.lower()
        if hint_lower == 'cw':
            return "G02"
        elif hint_lower == 'ccw':
            return "G03"

    cx, cy = current
    dx, dy = destination
    ax, ay = center

    # Vector from center to current
    vec_to_current_x = cx - ax
    vec_to_current_y = cy - ay

    # Vector from center to destination
    vec_to_dest_x = dx - ax
    vec_to_dest_y = dy - ay

    # Cross product (2D): determines if destination is CW or CCW from current
    # Positive cross product = CCW rotation, Negative = CW rotation
    cross = vec_to_current_x * vec_to_dest_y - vec_to_current_y * vec_to_dest_x

    if cross > 0:
        return "G03"  # Counter-clockwise
    else:
        return "G02"  # Clockwise


def calculate_ij_offsets(
    current: Tuple[float, float],
    center: Tuple[float, float]
) -> Tuple[float, float]:
    """
    Calculate I, J offsets for arc commands.

    I and J are the offsets from the current position to the arc center.

    Args:
        current: Current position (x, y)
        center: Arc center (x, y)

    Returns:
        Tuple of (I, J) offsets
    """
    cx, cy = current
    ax, ay = center

    i = ax - cx
    j = ay - cy

    return (i, j)
