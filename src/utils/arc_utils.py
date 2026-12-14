"""Arc direction and offset calculation utilities."""
import math
from typing import Dict, List, Tuple, Optional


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


# An arc as it is drawn is often a few thousandths out: its centre is not quite
# the same distance from both its ends, because coordinates are typed to three
# places. Up to this much is put right; more is a mistake in the drawing, and
# the checks before a cut refuse it (program_checks.py, "arcs close")
ARC_REPAIR_TOLERANCE = 0.005  # inches


def close_arc_center(
    start: Tuple[float, float],
    end: Tuple[float, float],
    center: Tuple[float, float],
    tolerance: float = ARC_REPAIR_TOLERANCE
) -> Tuple[float, float]:
    """
    The centre of an arc, moved the least it can be so that it is the same
    distance from both ends of the arc.

    Only an arc that is out by no more than `tolerance` is put right, and
    only if its centre moves by no more than twice that. Any other arc is
    given back as it was.

    Args:
        start: (x, y) where the arc starts
        end: (x, y) where it ends
        center: (x, y) of its centre as drawn
        tolerance: The most the two radii may differ and still be put right

    Returns:
        (x, y) of the centre to cut with
    """
    start_radius = math.hypot(start[0] - center[0], start[1] - center[1])
    end_radius = math.hypot(end[0] - center[0], end[1] - center[1])
    chord = math.hypot(end[0] - start[0], end[1] - start[1])
    if start_radius == end_radius or abs(start_radius - end_radius) > tolerance or chord < 1e-9:
        return center
    # Every point the same distance from both ends lies on the line through the
    # middle of the chord, square to it: move the centre straight onto that line
    along_x, along_y = (end[0] - start[0]) / chord, (end[1] - start[1]) / chord
    middle_x, middle_y = (start[0] + end[0]) / 2, (start[1] + end[1]) / 2
    off_line = (center[0] - middle_x) * along_x + (center[1] - middle_y) * along_y
    if abs(off_line) > 2 * tolerance:
        return center
    return center[0] - off_line * along_x, center[1] - off_line * along_y


def close_path_arcs(path: List[Dict], tolerance: float = ARC_REPAIR_TOLERANCE) -> List[Dict]:
    """
    A line path with each of its arcs put right where it is a little out
    (see close_arc_center). The points are copies; the path given is not changed.

    Args:
        path: List of point dicts with x, y and, for an arc, arc_center_x and arc_center_y

    Returns:
        The path to cut
    """
    closed = [dict(point) for point in path]
    for before, point in zip(closed, closed[1:]):
        if point.get('line_type') != 'arc' or point.get('arc_center_x') is None \
                or point.get('arc_center_y') is None:
            continue
        point['arc_center_x'], point['arc_center_y'] = close_arc_center(
            (before.get('x', 0), before.get('y', 0)), (point.get('x', 0), point.get('y', 0)),
            (point['arc_center_x'], point['arc_center_y']), tolerance)
    return closed
