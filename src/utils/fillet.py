"""Rounded corners on a path.

A point of a path may carry a corner radius: the sharp corner there is
replaced by an arc of that radius that meets both lines smoothly. The path
that results is ordinary straight moves and arcs, so tool compensation,
lead-ins and G-code generation need to know nothing about it.
"""
import math
from collections import defaultdict
from typing import Dict, List, NamedTuple, Optional, Tuple

from .lead_in import is_closed_path
from .tool_compensation import CORNER_X, CORNER_Y

RADIUS_KEY = 'corner_radius'
# Two positions closer than this are one position
_SAME_PLACE = 1e-6


class RoundedPath(NamedTuple):
    """A path with its corners rounded.

    points: The path, as straight moves and arcs, without corner radii. The
        points of a rounded corner carry the corner itself (corner_x, corner_y).
    sources: For each of those points, the index of the point it came from.
    problems: (index, message) for each corner that could not be rounded.
        Such a corner is left sharp.
    """
    points: List[Dict]
    sources: List[int]
    problems: List[Tuple[int, str]]


class _Corner(NamedTuple):
    radius: float
    trim: float                  # How much of each line the rounding takes
    tangent_in: Tuple[float, float]
    tangent_out: Tuple[float, float]
    center: Tuple[float, float]
    direction: str               # 'cw' or 'ccw'
    segment_in: int              # The lines that meet here, each named by
    segment_out: int             # the index of the point it ends on


def _fit_corner(before: Dict, at: Dict, after: Dict, radius: float) -> Optional[Tuple]:
    """
    The arc that rounds the corner at ``at`` on the way from ``before`` to ``after``.

    Returns:
        (trim, tangent_in, tangent_out, center, direction), or None where the
        path runs straight on and there is no corner

    Raises:
        ValueError: If there is no way to round it; the message says why
    """
    in_x, in_y = at['x'] - before['x'], at['y'] - before['y']
    out_x, out_y = after['x'] - at['x'], after['y'] - at['y']
    in_length, out_length = math.hypot(in_x, in_y), math.hypot(out_x, out_y)
    if in_length < _SAME_PLACE or out_length < _SAME_PLACE:
        raise ValueError('it is in the same place as the point next to it')
    in_x, in_y = in_x / in_length, in_y / in_length
    out_x, out_y = out_x / out_length, out_y / out_length

    cross = in_x * out_y - in_y * out_x
    dot = in_x * out_x + in_y * out_y
    if abs(cross) < 1e-9:
        if dot > 0:
            return None
        raise ValueError('the path doubles back on itself there')

    # The turn is 0 for straight on; the trim grows with it
    trim = radius * math.tan(math.atan2(abs(cross), dot) / 2)
    side = 1 if cross > 0 else -1  # A left turn is counter-clockwise
    tangent_in = (at['x'] - in_x * trim, at['y'] - in_y * trim)
    tangent_out = (at['x'] + out_x * trim, at['y'] + out_y * trim)
    center = (tangent_in[0] - in_y * radius * side, tangent_in[1] + in_x * radius * side)
    return trim, tangent_in, tangent_out, center, 'ccw' if side > 0 else 'cw'


def round_corners(points: List[Dict]) -> RoundedPath:
    """
    Replace each corner that has a radius with an arc.

    Args:
        points: A path as the engine takes it (x, y, line_type, arc centre),
            where a point may also have 'corner_radius'. On a closed path the
            corner where it closes takes the radius of the first point, or
            else of the last.

    Returns:
        The rounded path. A corner is left sharp, and reported, when it is
        not between two straight lines, when the radius does not fit the
        lines, or when it is the end of an open path.
    """
    count = len(points)
    plain = [{key: value for key, value in point.items() if key != RADIUS_KEY} for point in points]
    radii = [point.get(RADIUS_KEY) or 0 for point in points]
    problems: List[Tuple[int, str]] = []
    if not points:
        return RoundedPath([], [], [])

    # Each wanted corner, by the index of the point that has its radius:
    # (point before, point after, line in, line out)
    wanted = {index: (index - 1, index + 1, index, index + 1)
              for index in range(1, count - 1) if radii[index]}
    closing = None
    if count > 2 and is_closed_path(points):
        closing = 0 if radii[0] else count - 1
        if radii[closing]:
            wanted[closing] = (count - 2, 1, count - 1, 1)
    else:
        for index in sorted({0, count - 1}):
            if radii[index]:
                problems.append((index, f"Point {index + 1} is an end of the path, so it has no "
                                        "corner to round. Close the path, or clear its corner radius"))

    corners: Dict[int, _Corner] = {}
    for index, (before, after, segment_in, segment_out) in wanted.items():
        cannot = f"Point {index + 1} can't be rounded: "
        if 'arc' in (plain[segment_in].get('line_type'), plain[segment_out].get('line_type')):
            problems.append((index, cannot + 'only a corner between two straight lines can be'))
            continue
        try:
            fit = _fit_corner(plain[before], plain[index], plain[after], radii[index])
        except ValueError as error:
            problems.append((index, cannot + str(error)))
            continue
        if fit:
            corners[index] = _Corner(radii[index], *fit, segment_in, segment_out)

    def length(segment: int) -> float:
        return math.hypot(plain[segment]['x'] - plain[segment - 1]['x'],
                          plain[segment]['y'] - plain[segment - 1]['y'])

    def too_big(index: int, detail: str) -> None:
        problems.append((index, f'Point {index + 1}: a corner radius of '
                                f'{corners[index].radius:g}" is too big. {detail}'))
        del corners[index]

    # First the corners that don't fit their own lines, so that a corner that
    # does fit isn't blamed for the one beside it
    for index, corner in list(corners.items()):
        shortest = min(length(corner.segment_in), length(corner.segment_out))
        if corner.trim > shortest + _SAME_PLACE:
            too_big(index, f'It takes {corner.trim:.3f}" from each line at the corner, '
                           f'and one of them is only {shortest:.3f}" long')

    # Then the ones that don't fit together: two rounded corners share the line between them
    used = defaultdict(float)
    for corner in corners.values():
        used[corner.segment_in] += corner.trim
        used[corner.segment_out] += corner.trim
    for index, corner in list(corners.items()):
        for segment in (corner.segment_in, corner.segment_out):
            if used[segment] > length(segment) + _SAME_PLACE:
                too_big(index, f'It and the rounded corner next to it take {used[segment]:.3f}" from '
                               f'the line between them, which is only {length(segment):.3f}" long')
                break

    rounded: List[Dict] = []
    sources: List[int] = []

    def add(point: Dict, source: int) -> None:
        rounded.append(point)
        sources.append(source)

    def add_corner(corner: _Corner, source: int) -> None:
        # Both points say which corner they round, for a tool too big to follow it
        at = {CORNER_X: plain[source]['x'], CORNER_Y: plain[source]['y']}
        # No straight move when the rounding starts where the path already is
        if math.dist((rounded[-1]['x'], rounded[-1]['y']), corner.tangent_in) > _SAME_PLACE:
            add({'x': corner.tangent_in[0], 'y': corner.tangent_in[1], 'line_type': 'straight', **at}, source)
        add({
            'x': corner.tangent_out[0], 'y': corner.tangent_out[1], 'line_type': 'arc',
            'arc_center_x': corner.center[0], 'arc_center_y': corner.center[1],
            'arc_direction': corner.direction, **at,
        }, source)

    # A closed path with its closing corner rounded starts where that arc ends
    closing_corner = corners.get(closing)
    if closing_corner:
        add({**plain[0], 'x': closing_corner.tangent_out[0], 'y': closing_corner.tangent_out[1]}, 0)
    else:
        add(plain[0], 0)
    for index in range(1, count - 1):
        if index in corners:
            add_corner(corners[index], index)
        else:
            add(plain[index], index)
    if closing_corner:
        add_corner(closing_corner, count - 1)
    elif count > 1:
        add(plain[-1], count - 1)

    problems.sort()
    return RoundedPath(rounded, sources, problems)
