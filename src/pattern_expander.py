"""Pattern expansion utilities for G-code generation.

Expands pattern definitions (linear, grid) into individual coordinates, and
finds the patterns in a list of coordinates.
"""
from collections import Counter
from typing import Any, Dict, Iterator, List, Optional, Tuple

from .utils.tool_compensation import CORNER_X, CORNER_Y


def expand_linear_pattern(
    start_x: float,
    start_y: float,
    axis: str,
    spacing: float,
    count: int
) -> List[Tuple[float, float]]:
    """
    Expand a linear pattern into individual points.

    Args:
        start_x: Starting X coordinate
        start_y: Starting Y coordinate
        axis: Pattern axis ('x', 'x+', 'x-', 'y', 'y+', 'y-')
              'x'/'x+' = positive X, 'x-' = negative X
              'y'/'y+' = positive Y, 'y-' = negative Y
        spacing: Distance between points (always positive)
        count: Number of points

    Returns:
        List of (x, y) coordinate tuples
    """
    axis = axis.lower().strip()
    # Determine direction multiplier
    if axis.startswith('x'):
        sign = -1 if axis.endswith('-') else 1
        return [(start_x + i * spacing * sign, start_y) for i in range(count)]
    else:
        sign = -1 if axis.endswith('-') else 1
        return [(start_x, start_y + i * spacing * sign) for i in range(count)]


def expand_grid_pattern(
    start_x: float,
    start_y: float,
    x_spacing: float,
    y_spacing: float,
    x_count: int,
    y_count: int
) -> List[Tuple[float, float]]:
    """
    Expand a grid pattern into individual points.

    Points are generated row by row (Y-major order).

    Args:
        start_x: Starting X coordinate
        start_y: Starting Y coordinate
        x_spacing: Spacing between columns
        y_spacing: Spacing between rows
        x_count: Number of columns
        y_count: Number of rows

    Returns:
        List of (x, y) coordinate tuples
    """
    points = []
    for row in range(y_count):
        for col in range(x_count):
            x = start_x + col * x_spacing
            y = start_y + row * y_spacing
            points.append((x, y))
    return points


def expand_drill_operations(operations: List[Dict[str, Any]]) -> List[Tuple[float, float]]:
    """
    Expand all drill operations to individual points.

    Args:
        operations: List of drill operation dicts from project.operations['drill_holes']

    Returns:
        List of (x, y) coordinate tuples for all drill points
    """
    points = []

    for op in operations:
        op_type = op.get('type', 'single')

        if op_type == 'single':
            points.append((op['x'], op['y']))

        elif op_type == 'pattern_linear':
            expanded = expand_linear_pattern(
                op['start_x'], op['start_y'],
                op['axis'], op['spacing'], op['count']
            )
            points.extend(expanded)

        elif op_type == 'pattern_grid':
            expanded = expand_grid_pattern(
                op['start_x'], op['start_y'],
                op['x_spacing'], op['y_spacing'],
                op['x_count'], op['y_count']
            )
            points.extend(expanded)

    return points


def expand_circular_operations(operations: List[Dict[str, Any]]) -> List[Dict[str, float]]:
    """
    Expand all circular cut operations.

    Args:
        operations: List of circular cut dicts from project.operations['circular_cuts']

    Returns:
        List of dicts with 'center_x', 'center_y', 'diameter', and lead-in settings
    """
    circles = []

    for op in operations:
        op_type = op.get('type', 'single')

        # Extract settings that should be preserved when expanding
        lead_in_settings = {
            'depth': op.get('depth'),
            'lead_in_mode': op.get('lead_in_mode', 'auto'),
            'lead_in_type': op.get('lead_in_type', 'trace'),
            'lead_in_approach_angle': op.get('lead_in_approach_angle', 90)
        }

        if op_type == 'single':
            circles.append({
                'center_x': op['center_x'],
                'center_y': op['center_y'],
                'diameter': op['diameter'],
                'compensation': op.get('compensation', 'interior'),
                **lead_in_settings
            })

        elif op_type == 'pattern_linear':
            centers = expand_linear_pattern(
                op['start_center_x'], op['start_center_y'],
                op['axis'], op['spacing'], op['count']
            )
            for cx, cy in centers:
                circles.append({
                    'center_x': cx,
                    'center_y': cy,
                    'diameter': op['diameter'],
                    'compensation': op.get('compensation', 'interior'),
                    **lead_in_settings
                })

    return circles


def expand_hexagonal_operations(operations: List[Dict[str, Any]]) -> List[Dict[str, float]]:
    """
    Expand all hexagonal cut operations.

    Args:
        operations: List of hexagonal cut dicts from project.operations['hexagonal_cuts']

    Returns:
        List of dicts with 'center_x', 'center_y', 'flat_to_flat', and lead-in settings
    """
    hexagons = []

    for op in operations:
        op_type = op.get('type', 'single')

        # Extract settings that should be preserved when expanding
        lead_in_settings = {
            'depth': op.get('depth'),
            'lead_in_mode': op.get('lead_in_mode', 'auto'),
            'lead_in_type': op.get('lead_in_type', 'trace'),
            'lead_in_approach_angle': op.get('lead_in_approach_angle', 90)
        }

        if op_type == 'single':
            hexagons.append({
                'center_x': op['center_x'],
                'center_y': op['center_y'],
                'flat_to_flat': op['flat_to_flat'],
                'compensation': op.get('compensation', 'interior'),
                **lead_in_settings
            })

        elif op_type == 'pattern_linear':
            centers = expand_linear_pattern(
                op['start_center_x'], op['start_center_y'],
                op['axis'], op['spacing'], op['count']
            )
            for cx, cy in centers:
                hexagons.append({
                    'center_x': cx,
                    'center_y': cy,
                    'flat_to_flat': op['flat_to_flat'],
                    'compensation': op.get('compensation', 'interior'),
                    **lead_in_settings
                })

    return hexagons


def expand_line_operations(operations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Expand all line cut operations.

    Single line cuts pass through unchanged. Linear patterns duplicate the
    line cut's points at each offset position along the pattern axis.

    Args:
        operations: List of line cut dicts from project.operations['line_cuts']

    Returns:
        List of line cut dicts with points, compensation, and lead-in settings
    """
    line_cuts = []

    for op in operations:
        op_type = op.get('type', 'single')

        # Extract shared settings
        shared = {
            'compensation': op.get('compensation', 'none'),
            'hold_time': op.get('hold_time', 0),
            'depth': op.get('depth'),
            'lead_in_mode': op.get('lead_in_mode', 'auto'),
            'lead_in_type': op.get('lead_in_type', 'ramp'),
            'lead_in_approach_angle': op.get('lead_in_approach_angle', 90),
        }

        if op_type == 'single' or op_type not in ('single', 'pattern_linear'):
            # Pass through unchanged (includes legacy ops without type field)
            line_cuts.append(op)

        elif op_type == 'pattern_linear':
            offsets = expand_linear_pattern(
                0, 0,
                op['axis'], op['spacing'], op['count']
            )
            base_points = op.get('points', [])
            for dx, dy in offsets:
                offset_points = []
                for pt in base_points:
                    new_pt = dict(pt)
                    new_pt['x'] = pt['x'] + dx
                    new_pt['y'] = pt['y'] + dy
                    if 'arc_center_x' in pt:
                        new_pt['arc_center_x'] = pt['arc_center_x'] + dx
                    if 'arc_center_y' in pt:
                        new_pt['arc_center_y'] = pt['arc_center_y'] + dy
                    if CORNER_X in pt:
                        new_pt[CORNER_X] = pt[CORNER_X] + dx
                        new_pt[CORNER_Y] = pt[CORNER_Y] + dy
                    offset_points.append(new_pt)
                line_cuts.append({**shared, 'points': offset_points})

    return line_cuts


def expand_all_operations(operations: Dict[str, List]) -> Dict[str, List]:
    """
    Expand all operations in a project.

    Args:
        operations: Project operations dict with drill_holes, circular_cuts,
                   hexagonal_cuts, and line_cuts

    Returns:
        Dict with expanded operations:
        - drill_points: List of (x, y) tuples
        - circular_cuts: List of dicts with center_x, center_y, diameter
        - hexagonal_cuts: List of dicts with center_x, center_y, flat_to_flat
        - line_cuts: List of line cut dicts (unchanged)
    """
    return {
        'drill_points': expand_drill_operations(operations.get('drill_holes', [])),
        'circular_cuts': expand_circular_operations(operations.get('circular_cuts', [])),
        'hexagonal_cuts': expand_hexagonal_operations(operations.get('hexagonal_cuts', [])),
        'line_cuts': expand_line_operations(operations.get('line_cuts', []))
    }


# --- Finding patterns ---

SAME_PLACE = 0.0002         # inches: coordinates this close are one row or column
PATTERN_TOLERANCE = 0.002   # inches: how far a pattern may put a hole from where it was
MIN_IN_A_ROW = 3            # fewer evenly spaced holes than this are not a pattern
_SPACINGS_TRIED = 4         # the most common spacings each way

# A pattern found: its columns and rows, as indexes, and the spacings
_Found = Tuple[List[int], List[int], Optional[float], Optional[float]]


def find_patterns(points: List[Tuple[float, float]]) -> List[Dict[str, Any]]:
    """
    Describe holes with as few rows and grids as is practical.

    Takes the biggest pattern, then the biggest of what is left, and so on. A
    pattern covers only places that have a hole, and no hole is in two.

    Returns:
        A list of dicts, patterns first, in the shape a drill operation's points
        are stored in: 'single' (x, y), 'linear' (x, y, axis, spacing, count)
        or 'grid' (x, y, x_spacing, y_spacing, x_count, y_count)
    """
    singles = [{'type': 'single', 'x': round(x, 4), 'y': round(y, 4)} for x, y in points]
    xs, ys = _lines([x for x, _ in points]), _lines([y for _, y in points])
    cells = {(_line_at(xs, x), _line_at(ys, y)): i for i, (x, y) in enumerate(points)}
    if len(cells) != len(points):
        return singles   # two holes in one place: leave them for a person to see

    left, found = dict(cells), []
    while True:
        best = _biggest_pattern(left, xs, ys)
        if best is None:
            break
        columns, rows, x_spacing, y_spacing = best
        for column in columns:
            for row in rows:
                del left[column, row]
        at = {'x': round(xs[columns[0]], 4), 'y': round(ys[rows[0]], 4)}
        if len(rows) == 1:
            found.append({'type': 'linear', **at, 'axis': 'x+',
                          'spacing': x_spacing, 'count': len(columns)})
        elif len(columns) == 1:
            found.append({'type': 'linear', **at, 'axis': 'y+',
                          'spacing': y_spacing, 'count': len(rows)})
        else:
            found.append({'type': 'grid', **at, 'x_spacing': x_spacing, 'y_spacing': y_spacing,
                          'x_count': len(columns), 'y_count': len(rows)})
    found += [singles[i] for i in sorted(left.values())]
    return found if _same_holes(found, points) else singles


def expand_pattern(point: Dict[str, Any]) -> List[Tuple[float, float]]:
    """The places one of find_patterns' results covers."""
    if point['type'] == 'linear':
        return expand_linear_pattern(
            point['x'], point['y'], point['axis'], point['spacing'], point['count'])
    if point['type'] == 'grid':
        return expand_grid_pattern(point['x'], point['y'], point['x_spacing'],
                                   point['y_spacing'], point['x_count'], point['y_count'])
    return [(point['x'], point['y'])]


def _lines(values: List[float]) -> List[float]:
    """The distinct values, in order."""
    lines: List[float] = []
    for value in sorted(values):
        if not lines or value - lines[-1] > SAME_PLACE:
            lines.append(value)
    return lines


def _line_at(lines: List[float], value: float) -> int:
    return min(range(len(lines)), key=lambda i: abs(lines[i] - value))


def _spacings(cells, lines: List[float], along: int) -> List[float]:
    """The most common distances between neighbours. Rounded as G-code writes
    them, since a loop repeats the rounded distance."""
    ordered = sorted(cells, key=lambda cell: (cell[1 - along], cell[along]))
    gaps = Counter(
        round(lines[b[along]] - lines[a[along]], 4)
        for a, b in zip(ordered, ordered[1:]) if a[1 - along] == b[1 - along])
    return [gap for gap, _ in gaps.most_common(_SPACINGS_TRIED)]


def _runs(lines: List[float], spacing: Optional[float]) -> List[List[int]]:
    """The lines split into evenly spaced runs. Each stays within half the
    tolerance of even, so any part of it is within the tolerance."""
    if spacing is None:
        return [[i] for i in range(len(lines))]
    runs, used = [], set()
    for first in range(len(lines)):
        if first in used:
            continue
        run, i = [first], first + 1
        while i < len(lines):
            off = lines[i] - (lines[first] + len(run) * spacing)
            if off > PATTERN_TOLERANCE / 2:
                break
            if abs(off) <= PATTERN_TOLERANCE / 2 and i not in used:
                run.append(i)
            i += 1
        used.update(run)
        runs.append(run)
    return runs


def _biggest_pattern(cells, xs: List[float], ys: List[float]) -> Optional[_Found]:
    """The row or grid with the most holes, or None if no pattern is left."""
    best, most = None, 0
    for x_spacing in _spacings(cells, xs, 0) + [None]:
        column_runs = _runs(xs, x_spacing)
        for y_spacing in _spacings(cells, ys, 1) + [None]:
            for columns in column_runs:
                for rows in _runs(ys, y_spacing):
                    if len(columns) * len(rows) <= most:
                        continue
                    for left, right, top, bottom in _full_blocks(cells, columns, rows):
                        wide, tall = right - left, bottom - top
                        if wide * tall > most and max(wide, tall) >= MIN_IN_A_ROW \
                                and not _far_apart(wide, x_spacing, tall, y_spacing):
                            most = wide * tall
                            best = (columns[left:right], rows[top:bottom], x_spacing, y_spacing)
    return best


def _far_apart(wide: int, x_spacing: Optional[float],
               tall: int, y_spacing: Optional[float]) -> bool:
    """Whether a block is only two rows (or columns) further apart than they are
    long. Those are easier to understand, and to edit, as two separate rows."""
    return (tall == 2 and wide > 1 and y_spacing > (wide - 1) * x_spacing
            or wide == 2 and tall > 1 and x_spacing > (tall - 1) * y_spacing)


def _full_blocks(cells, columns: List[int], rows: List[int]) -> Iterator[Tuple[int, int, int, int]]:
    """Every block with a hole in all its places that can't be made any bigger, as
    (left, right, top, bottom). The usual largest-rectangle-in-a-histogram walk."""
    heights = [0] * len(columns)
    for r, row in enumerate(rows):
        open_blocks: List[Tuple[int, int]] = []   # (left edge, height), getting taller
        for c in range(len(columns) + 1):
            if c < len(columns):
                heights[c] = heights[c] + 1 if (columns[c], row) in cells else 0
            height = heights[c] if c < len(columns) else 0
            left = c
            while open_blocks and open_blocks[-1][1] >= height:
                left, tall = open_blocks.pop()
                if tall:
                    yield left, c, r + 1 - tall, r + 1
            open_blocks.append((left, height))


def _same_holes(found: List[Dict[str, Any]], points: List[Tuple[float, float]]) -> bool:
    """Whether the patterns make exactly these holes: none missing, extra or twice."""
    made = [place for point in found for place in expand_pattern(point)]
    if len(made) != len(points):
        return False
    reach = PATTERN_TOLERANCE + SAME_PLACE
    near: Dict[Tuple[int, int], List[Tuple[float, float]]] = {}
    for x, y in points:
        near.setdefault((round(x / 0.01), round(y / 0.01)), []).append((x, y))
    for x, y in made:
        column, row = round(x / 0.01), round(y / 0.01)
        match = next((
            (cell, hole) for cell in ((column + i, row + j) for i in (-1, 0, 1) for j in (-1, 0, 1))
            for hole in near.get(cell, ())
            if abs(hole[0] - x) <= reach and abs(hole[1] - y) <= reach), None)
        if match is None:
            return False
        near[match[0]].remove(match[1])
    return True
