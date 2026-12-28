"""A part's jobs as a plain shape: closed loops, each with a depth.

GPRO stores cuts, not a solid. This reads them as the geometry they leave
behind, as designed: tool compensation, lead-ins and passes play no part.
Rows, grids, arcs and rounded corners are worked out by the code that makes the
G-code, so the two can't disagree.

Reading never fails on a bad part. What could not be read is left for the
guards (guards.py) to report.
"""
import math
from functools import cached_property
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from src.constants import JOB_TYPE_DRILL
from src.hexagon_generator import calculate_hexagon_vertices
from src.pattern_expander import expand_all_operations
from src.utils.arc_utils import calculate_arc_direction
from src.utils.lead_in import is_closed_path
from src.utils.units import mm_to_inches
from web.services.operation_service import OperationService

XY = Tuple[float, float]
SAME_PLACE = 0.0001             # inches
_ARC_STEP = math.radians(3)     # how finely an arc is followed when comparing loops


class Edge(NamedTuple):
    """A straight side, or an arc if it has a centre."""
    start: XY
    end: XY
    center: Optional[XY] = None
    clockwise: bool = False

    def points(self) -> List[XY]:
        """Places along it, from its start up to but not including its end."""
        if not self.center:
            return [self.start]
        (cx, cy), radius = self.center, math.dist(self.start, self.center)
        first, last = (math.atan2(y - cy, x - cx) for x, y in (self.start, self.end))
        sweep = (first - last if self.clockwise else last - first) % math.tau
        steps = max(1, math.ceil(sweep / _ARC_STEP))
        turn = (-sweep if self.clockwise else sweep) / steps
        return [(cx + radius * math.cos(first + turn * i), cy + radius * math.sin(first + turn * i))
                for i in range(steps)]


class Cut:
    """One loop that is cut: a hole, pocket or outside edge."""

    def __init__(self, job: Dict, operation: Dict, side: str, depth: Optional[float],
                 edges: Optional[List[Edge]] = None, center: Optional[XY] = None,
                 diameter: Optional[float] = None, closed: bool = True):
        self.job = job
        self.operation = operation
        self.side = side            # 'interior', 'exterior' or 'none' (on the line)
        self.depth = depth          # None goes all the way through
        self.edges = edges          # A path or hexagon; None for a circle
        self.center = center        # A circle
        self.diameter = diameter    # None if it isn't known (a drill job with no drill)
        self.closed = closed
        self.key = None             # Which cut of the part it is, the same from one edit to the next

    @property
    def outside(self) -> bool:
        """Cut round the outside, all the way through: the edge of the part."""
        return self.side == 'exterior' and self.depth is None

    @property
    def is_mark(self) -> bool:
        """Run on the line and stopping part-way, such as an etched label: it
        changes nothing about how the part fits, so Onshape does without it."""
        return self.side == 'none' and self.depth is not None

    @cached_property
    def polygon(self) -> Optional[np.ndarray]:
        """The loop as many short straight sides, or None if there is no loop."""
        if self.edges is None:
            if not self.diameter:
                return None
            angles = np.arange(0, math.tau, _ARC_STEP)
            return np.array(self.center) + self.diameter / 2 * np.column_stack(
                (np.cos(angles), np.sin(angles)))
        if not self.closed or len(self.edges) < 2:
            return None
        points = np.array([point for edge in self.edges for point in edge.points()])
        x, y = (points - points[0]).T
        area = abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2
        crossed = _crossings(points, points).any()
        return points if area > 1e-6 or crossed else None


class Tube(NamedTuple):
    """A rectangular tube and what is cut on each of its four sides. On every
    side X runs along the tube and Y across the side (web/services/tube_service.py)."""
    width: Optional[float]      # Across sides 1 and 3
    height: Optional[float]     # Across sides 2 and 4
    wall: Optional[float]
    length: Optional[float]
    sides: Dict[int, List[Cut]]     # A side that is the same as its opposite has that side's cuts, mirrored
    undecided: List[int]            # Sides with no cuts and nothing said about them

    def across(self, side: int) -> Optional[float]:
        return self.height if side in (2, 4) else self.width

    def cut_off(self, side: int, cut: Cut) -> Optional[Tuple[float, str]]:
        """
        (x, which end) if a cut goes straight across a side and through it, as
        GPRO's Cut Off makes them: 'end' if what is kept is nearer the stop
        than the cut, 'start' if it is further.
        """
        across = self.across(side)
        if cut.edges is None or len(cut.edges) != 1 or cut.depth is not None or not across \
                or cut.side not in ('interior', 'exterior'):
            return None
        edge = cut.edges[0]
        if edge.center or abs(edge.start[0] - edge.end[0]) > SAME_PLACE or any(
                abs(a - b) > SAME_PLACE for a, b in zip(sorted((edge.start[1], edge.end[1])), (0, across))):
            return None
        # With nothing inside the line, 'exterior' is to the right of the way the tool goes
        tool_past = (edge.end[1] > edge.start[1]) == (cut.side == 'exterior')
        return round(edge.start[0], 4), 'end' if tool_past else 'start'

    @property
    def ends(self) -> Tuple[float, Optional[float]]:
        """Where the tube that is kept starts and ends: at a cut across all four
        sides, or else at 0 and its length."""
        across_all = set.intersection(*(
            {found for found in (self.cut_off(side, cut) for cut in cuts) if found}
            for side, cuts in self.sides.items()))
        return (max((x for x, end in across_all if end == 'start'), default=0.0),
                min((x for x, end in across_all if end == 'end'), default=self.length))

    def is_end(self, side: int, cut: Cut) -> bool:
        """Whether a cut is one of those the tube ends at."""
        found = self.cut_off(side, cut)
        return bool(found) and found[0] in self.ends

    def holes(self, side: int) -> List[Cut]:
        """A side's holes and pockets that are closed loops of a known size."""
        return [cut for cut in self.sides[side] if cut.polygon is not None]


class Shape(NamedTuple):
    part: Dict
    material: Optional[Dict]
    thickness: Optional[float]
    cuts: List[Cut]             # All but the marks
    path_problems: List[Tuple[Dict, Dict, Optional[str], str]]  # job, operation, point id, message
    linked_to: Optional[str] = None     # Where in Onshape it already is, in words
    tube: Optional[Tube] = None         # Set if the stock is a tube: then ``thickness`` is its wall
    marks: Sequence[Cut] = ()           # Left out of Onshape: see ``Cut.is_mark``

    @property
    def outlines(self) -> List[Cut]:
        return [cut for cut in self.cuts if cut.outside]

    @property
    def holes(self) -> List[Cut]:
        """Holes and pockets that are closed loops of a known size."""
        return [cut for cut in self.cuts if not cut.outside and cut.polygon is not None]


# --- Reading a part ---

def read_shape(part: Dict, material: Optional[Dict], tools: List[Dict],
               linked_to: Optional[str] = None) -> Shape:
    is_tube = (material or {}).get('form') == 'tube'
    thickness = (material or {}).get('wall_thickness' if is_tube else 'thickness')
    sizes = {tool['id']: mm_to_inches(tool['size']) if tool.get('size_unit') == 'mm' else tool['size']
             for tool in tools}
    cuts, marks, path_problems, by_job = [], [], [], {}
    for job in part['jobs']:
        for operation in job['operations']:
            read = _read_operation(job, operation, thickness, sizes.get(job.get('tool_id')))
            found = [cut for cut in read if not cut.is_mark]
            cuts += found
            marks += [cut for cut in read if cut.is_mark]
            by_job.setdefault(job['id'], []).extend(found)
            if operation['type'] == 'line':
                path_problems += [(job, operation, point_id, message) for point_id, message
                                  in OperationService.path_problems(operation)]
    tube = _read_tube(part, material, by_job, thickness, sizes) if is_tube else None
    return Shape(part, material, thickness, cuts, path_problems, linked_to, tube, marks)


def _read_tube(part: Dict, material: Dict, by_job: Dict, thickness: Optional[float],
               sizes: Dict) -> Tube:
    """The cuts of a tube part side by side. A side that is the same as its
    opposite is given that side's cuts, mirrored by the code that mirrors them
    for the G-code."""
    answers = {side['side']: side.get('answer') for side in part.get('tube_sides') or []}
    tube = Tube(material.get('outer_width'), material.get('outer_height'), thickness,
                part.get('working_length'), {side: [] for side in (1, 2, 3, 4)},
                [side for side in (1, 2, 3, 4) if answers.get(side) is None])
    for job in part['jobs']:
        tube.sides[job.get('tube_side') or 1].extend(by_job.get(job['id'], []))
    for side, answer in answers.items():
        across = tube.across(side)
        if answer != 'same' or not across:
            continue
        for job in part['jobs']:
            if (job.get('tube_side') or 1) == (side + 1) % 4 + 1:
                for operation in OperationService.mirror(job['operations'], across):
                    tube.sides[side] += [cut for cut in _read_operation(
                        job, operation, thickness, sizes.get(job.get('tool_id'))) if not cut.is_mark]
    return tube


def _read_operation(job: Dict, operation: Dict, thickness: Optional[float],
                    tool_size: Optional[float]) -> List[Cut]:
    """Every loop an operation cuts, with rows and grids spread out."""
    cuts = _spread_out(job, operation, thickness, tool_size)
    for i, cut in enumerate(cuts):
        cut.key = f'{operation.get("id")}:{i}'
    return cuts


def _spread_out(job: Dict, operation: Dict, thickness: Optional[float],
                tool_size: Optional[float]) -> List[Cut]:
    found = expand_all_operations(OperationService.to_engine([operation]))
    if job['job_type'] == JOB_TYPE_DRILL:
        return [Cut(job, operation, 'interior', None, center=point, diameter=tool_size)
                for point in found['drill_points']]

    depth = operation.get('depth')
    if depth and thickness and depth > thickness - SAME_PLACE:
        depth = None
    common = (job, operation, operation['compensation'], depth or None)
    return (
        [Cut(*common, center=(c['center_x'], c['center_y']), diameter=c['diameter'])
         for c in found['circular_cuts']]
        + [Cut(*common, edges=_sides(calculate_hexagon_vertices(
            h['center_x'], h['center_y'], h['flat_to_flat']))) for h in found['hexagonal_cuts']]
        + [Cut(*common, edges=_path(cut['points']), closed=is_closed_path(cut['points'], SAME_PLACE))
           for cut in found['line_cuts'] if cut['points']])


def _sides(corners: List[XY]) -> List[Edge]:
    return [Edge(corner, corners[(i + 1) % len(corners)]) for i, corner in enumerate(corners)]


def _path(points: List[Dict]) -> List[Edge]:
    """A path as the engine takes it, as edges that meet exactly."""
    places = [(point['x'], point['y']) for point in points]
    if is_closed_path(points, SAME_PLACE):
        places[-1] = places[0]
    edges = []
    for start, end, point in zip(places, places[1:], points[1:]):
        if math.dist(start, end) < SAME_PLACE:
            continue
        if point.get('line_type') == 'arc':
            center = (point['arc_center_x'], point['arc_center_y'])
            clockwise = calculate_arc_direction(start, end, center, point.get('arc_direction')) == 'G02'
            edges.append(Edge(start, end, center, clockwise))
        else:
            edges.append(Edge(start, end))
    return edges


# --- Comparing loops ---

def _corners(polygon: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    return polygon, np.roll(polygon, -1, axis=0)


def _side_of(a, b, points):
    """Which side of each line a-b each point is on: positive for the left."""
    return ((b - a)[:, None, 0] * (points[None, :, 1] - a[:, None, 1])
            - (b - a)[:, None, 1] * (points[None, :, 0] - a[:, None, 0]))


def _crossings(first: np.ndarray, second: np.ndarray) -> np.ndarray:
    a, b = _corners(first)
    c, d = _corners(second)
    apart = _side_of(a, b, c) * _side_of(a, b, d) < 0
    return apart & (_side_of(c, d, a) * _side_of(c, d, b) < 0).T


def crosses(one: Cut, other: Cut) -> bool:
    # A hair's shift, so that edges lying exactly on each other count as crossing
    return bool(_crossings(one.polygon, other.polygon + (2.3e-5, 1.7e-5)).any())


def touches(one: Cut, other: Cut) -> bool:
    """Whether any corner of one is on the edge of the other."""
    return any(_nearest(a.polygon, b.polygon) < SAME_PLACE for a, b in ((one, other), (other, one)))


def _nearest(points: np.ndarray, polygon: np.ndarray) -> float:
    a, b = _corners(polygon)
    along = b - a
    offset = points[:, None] - a[None]
    share = np.clip((offset * along).sum(axis=2) / (along ** 2).sum(axis=1), 0, 1)
    return float(np.linalg.norm(offset - share[..., None] * along, axis=2).min())


def crosses_itself(cut: Cut) -> bool:
    return bool(_crossings(cut.polygon, cut.polygon).any())


def inside(one: Cut, other: Cut) -> bool:
    """Whether ``one`` is within ``other``, given that they don't cross."""
    x, y = one.polygon[0]
    a, b = _corners(other.polygon)
    spans = (a[:, 1] > y) != (b[:, 1] > y)
    a, b = a[spans], b[spans]
    at = a[:, 0] + (y - a[:, 1]) / (b[:, 1] - a[:, 1]) * (b[:, 0] - a[:, 0])
    return bool((at > x).sum() % 2)


def overlapping(cuts: List[Cut]) -> List[Tuple[int, int]]:
    """The pairs of cuts, by position in the list, that share any of the material."""
    if not cuts:
        return []
    low = np.array([cut.polygon.min(axis=0) for cut in cuts])
    high = np.array([cut.polygon.max(axis=0) for cut in cuts])
    pairs = []
    for i, cut in enumerate(cuts):
        near = np.all((low[i + 1:] < high[i]) & (high[i + 1:] > low[i]), axis=1)
        for j in np.flatnonzero(near) + i + 1:
            other = cuts[j]
            if crosses(cut, other) or inside(cut, other) or inside(other, cut):
                pairs.append((i, int(j)))
    return pairs
