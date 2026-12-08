"""Trace lead-in: the tool descends while it traces the line of the cut.

Instead of entering somewhere else and travelling to the profile, the tool
starts on the profile and goes down as it follows it. It never leaves the
channel it is cutting, so the entry is the same for interior and exterior
cuts and cannot run into anything beside the cut.

It works on any cut, described as a list of TraceSegments (straight moves
and arcs):

- A closed shape (a circle, a hexagon, a path that ends where it starts) is
  cut as laps that each drop a little, one pass depth per pass.
- An open path is traced there and back: down along the path to its end,
  then further down on the way back. Where the tool turns round it is
  cutting what two traverses have gone down, so a pass is at least two
  traverses: the deepest bite, at the ends, is then one pass depth.

Either way one flat lap at full depth finishes the cut, removing the slope
the last pass left. Its first move also takes the tool to exactly full
depth, since the relative moves of many laps are each rounded and can add
up a little out.

The slope is never steeper than the ramp angle. A lap of a long profile
takes a whole pass depth at a very shallow angle. A lap of a short one can
drop only a little, so a pass takes several laps.

Descending laps are written as relative moves (G91), so the same lines serve
inline and as a subroutine called once per pass (M98 with L), wherever the
shape is.
"""
import math
from dataclasses import dataclass, replace
from typing import Callable, List, Optional, Tuple

from .gcode_format import format_coordinate, generate_linear_move
from .lead_in import _user_angle_to_math_angle

Point = Tuple[float, float]
# Feed for a segment, given the segment
FeedFor = Callable[['TraceSegment'], float]

_TOLERANCE = 1e-6


@dataclass
class TraceSegment:
    """One move of a cut's path: a straight line, or an arc when it has a center."""
    start: Point
    end: Point
    center: Optional[Point] = None
    direction: Optional[str] = None  # 'G02' or 'G03', for an arc
    corner_feed_factor: float = 1.0

    @property
    def is_arc(self) -> bool:
        return self.center is not None

    @property
    def is_full_circle(self) -> bool:
        """An arc that ends where it starts."""
        return self.is_arc and math.dist(self.start, self.end) < _TOLERANCE

    @property
    def length(self) -> float:
        """Distance the tool travels in X and Y."""
        if not self.is_arc:
            return math.dist(self.start, self.end)
        radius = math.dist(self.start, self.center)
        if self.is_full_circle:
            return 2 * math.pi * radius
        start_angle = math.atan2(self.start[1] - self.center[1], self.start[0] - self.center[0])
        end_angle = math.atan2(self.end[1] - self.center[1], self.end[0] - self.center[0])
        sweep = start_angle - end_angle if self.direction == 'G02' else end_angle - start_angle
        return radius * (sweep % (2 * math.pi))

    def point_at(self, distance: float) -> Point:
        """The point `distance` along the move from its start."""
        if not self.is_arc:
            fraction = distance / self.length
            return (
                self.start[0] + fraction * (self.end[0] - self.start[0]),
                self.start[1] + fraction * (self.end[1] - self.start[1])
            )
        radius = math.dist(self.start, self.center)
        turned = distance / radius * (-1 if self.direction == 'G02' else 1)
        angle = math.atan2(self.start[1] - self.center[1], self.start[0] - self.center[0]) + turned
        return (
            self.center[0] + radius * math.cos(angle),
            self.center[1] + radius * math.sin(angle)
        )

    def reversed(self) -> 'TraceSegment':
        """The same move, made the other way."""
        direction = None
        if self.is_arc:
            direction = 'G03' if self.direction == 'G02' else 'G02'
        return replace(self, start=self.end, end=self.start, direction=direction)


def trace_length(segments: List[TraceSegment]) -> float:
    """Length of one lap of a path, in X and Y."""
    return sum(segment.length for segment in segments)


def reverse_trace(segments: List[TraceSegment]) -> List[TraceSegment]:
    """The same path, from its end back to its start."""
    return [segment.reversed() for segment in reversed(segments)]


def calculate_trace_laps(
    lap_length: float,
    pass_depth: float,
    ramp_angle: float,
    closed: bool = True
) -> int:
    """
    Number of laps a path needs to go down one pass depth.

    An open path takes at least two (there and back). At the end where the
    tool turns round, it cuts what the traverse before and the traverse
    after go down between them: twice one traverse's drop. With two or more
    traverses a pass, that is never more than the pass depth.

    Args:
        lap_length: Length of one lap of the path
        pass_depth: Depth to descend (positive value)
        ramp_angle: Steepest slope allowed, in degrees
        closed: True if the path ends where it starts

    Returns:
        Number of full laps (at least 1, or 2 for an open path)
    """
    fewest = 1 if closed else 2
    if lap_length <= 0 or pass_depth <= 0 or ramp_angle <= 0:
        return fewest
    max_drop_per_lap = lap_length * math.tan(math.radians(ramp_angle))
    return max(fewest, math.ceil(pass_depth / max_drop_per_lap - 1e-9))


def calculate_descent_feed(
    length: float,
    drop: float,
    feed_rate: float,
    plunge_rate: float
) -> float:
    """
    Feed for a move that goes down as it goes along: the cutting feed, held
    back so that the tool never goes down faster than the plunge rate.

    Args:
        length: Distance the move travels in X and Y
        drop: Depth the move descends (positive value)
        feed_rate: Feed the move would be cut at if it were flat
        plunge_rate: Fastest the tool may descend

    Returns:
        Feed rate for the move
    """
    travel = math.hypot(length, drop)
    if drop <= 0 or travel <= 0:
        return feed_rate
    return min(feed_rate, plunge_rate * travel / drop)


def polygon_start_at_angle(
    vertices: List[Point],
    center: Point,
    approach_angle: float
) -> Tuple[Point, List[Point]]:
    """
    Where a closed polygon's cut starts for an approach angle: the point of
    its outline that lies in that direction from its center.

    Args:
        vertices: The polygon's corners, in the order they are cut
        center: A point inside the polygon
        approach_angle: Direction from the center, in degrees (0=top, 90=right)

    Returns:
        (start point, the corners in cutting order from that point). Cutting
        the polygon is: start, each corner in turn, back to start.
    """
    math_angle = _user_angle_to_math_angle(approach_angle)
    ray_x, ray_y = math.cos(math_angle), math.sin(math_angle)
    count = len(vertices)

    for index in range(count):
        (px, py), (qx, qy) = vertices[index], vertices[(index + 1) % count]
        edge_x, edge_y = qx - px, qy - py
        to_edge_x, to_edge_y = px - center[0], py - center[1]
        denominator = ray_x * edge_y - ray_y * edge_x
        if abs(denominator) < _TOLERANCE:
            continue  # The ray runs along this edge
        along_ray = (to_edge_x * edge_y - to_edge_y * edge_x) / denominator
        along_edge = (to_edge_x * ray_y - to_edge_y * ray_x) / denominator
        if along_ray > 0 and -_TOLERANCE <= along_edge < 1 - _TOLERANCE:
            start = (px + along_edge * edge_x, py + along_edge * edge_y)
            return start, vertices[index + 1:] + vertices[:index + 1]

    return vertices[0], vertices[1:] + vertices[:1]


def _rounded(value: float) -> float:
    """
    A coordinate as the machine will read it. Rounded to 9 places first, so
    that a value exactly half way between two steps rounds the same way
    however it was worked out.
    """
    return float(format_coordinate(round(value, 9)))


def _center_offsets(segment: TraceSegment) -> str:
    """The I and J words of an arc: from where the machine is to the arc's center."""
    return (
        f"I{format_coordinate(segment.center[0] - _rounded(segment.start[0]))} "
        f"J{format_coordinate(segment.center[1] - _rounded(segment.start[1]))}"
    )


def generate_trace_lap(
    segments: List[TraceSegment],
    drop: float,
    feed_for: FeedFor,
    plunge_rate: float
) -> List[str]:
    """
    One lap of a path that goes down steadily by `drop` from start to end.

    The moves are relative (the caller sets G91). Each is the difference
    between two rounded distances from the start of the lap, so the moves of
    a lap add up exactly (laps do not drift) and are the same wherever the
    path is on the part.

    Args:
        segments: The path
        drop: Depth the lap descends (positive value)
        feed_for: Feed a segment would be cut at if it were flat
        plunge_rate: Fastest the tool may descend

    Returns:
        List of G-code command strings
    """
    lap_length = trace_length(segments)
    origin_x, origin_y = segments[0].start if segments else (0.0, 0.0)
    lines = []
    travelled = 0.0
    depth_before = 0.0

    def from_origin(point: Point) -> Point:
        return _rounded(point[0] - origin_x), _rounded(point[1] - origin_y)

    for segment in segments:
        if segment.length < _TOLERANCE:
            continue
        travelled += segment.length
        depth_after = drop * travelled / lap_length
        feed = calculate_descent_feed(
            segment.length, depth_after - depth_before, feed_for(segment), plunge_rate)
        z_word = f"Z{format_coordinate(_rounded(-depth_after) - _rounded(-depth_before))}"
        start_x, start_y = from_origin(segment.start)
        end_x, end_y = from_origin(segment.end)
        if segment.is_full_circle:
            xy_words = "X0 Y0"
        else:
            xy_words = f"X{format_coordinate(end_x - start_x)} Y{format_coordinate(end_y - start_y)}"
        if segment.is_arc:
            center_x, center_y = segment.center[0] - origin_x, segment.center[1] - origin_y
            lines.append(
                f"{segment.direction} {xy_words} {z_word} "
                f"I{format_coordinate(center_x - start_x)} J{format_coordinate(center_y - start_y)} "
                f"F{format_coordinate(feed, 1)}"
            )
        else:
            lines.append(f"G01 {xy_words} {z_word} F{format_coordinate(feed, 1)}")
        depth_before = depth_after

    return lines


def generate_trace_pass(
    segments: List[TraceSegment],
    pass_depth: float,
    laps: int,
    feed_for: FeedFor,
    plunge_rate: float,
    closed: bool = True,
    from_end: bool = False
) -> List[str]:
    """
    One pass of a cut: laps of its path that go down one pass depth in all.

    The tool must already be on the path, at the depth of the pass before.
    A closed path is lapped the same way every time and the tool ends where
    it started. An open path is traced there and back, turning round at each
    end, so after an odd number of laps the tool is at the other end.

    Args:
        segments: The path
        pass_depth: Depth this pass descends (positive value)
        laps: Number of laps the pass takes (see calculate_trace_laps)
        feed_for: Feed a segment would be cut at if it were flat
        plunge_rate: Fastest the tool may descend
        closed: True if the path ends where it starts
        from_end: For an open path, True if the tool is at the path's end

    Returns:
        List of G-code command strings
    """
    there, back = segments, reverse_trace(segments)
    lines = ["G91"]
    for lap in range(laps):
        forwards = closed or (lap % 2 == 0) != from_end
        # What the machine will read, so that the laps add up to the pass
        # depth however many there are
        drop = _rounded(pass_depth * (lap + 1) / laps) - _rounded(pass_depth * lap / laps)
        lines.extend(generate_trace_lap(
            there if forwards else back, drop, feed_for, plunge_rate))
    lines.append("G90")
    return lines


def generate_flat_lap(
    segments: List[TraceSegment],
    feed_for: FeedFor,
    depth: Optional[float] = None
) -> List[str]:
    """
    One lap of a path at the depth the tool is at, in absolute coordinates.

    Args:
        segments: The path
        feed_for: Feed for a segment
        depth: If given, the first move also takes the tool to exactly this
            depth (positive value), in case the moves before left it a
            little out

    Returns:
        List of G-code command strings
    """
    lines = []
    for segment in segments:
        if segment.length < _TOLERANCE:
            continue
        feed = feed_for(segment)
        z = -depth if depth is not None and not lines else None
        z_word = f"Z{format_coordinate(z)} " if z is not None else ""
        if segment.is_full_circle:
            lines.append(
                f"{segment.direction} {z_word}{_center_offsets(segment)} "
                f"F{format_coordinate(feed, 1)}")
        elif segment.is_arc:
            lines.append(
                f"{segment.direction} X{format_coordinate(segment.end[0])} "
                f"Y{format_coordinate(segment.end[1])} {z_word}{_center_offsets(segment)} "
                f"F{format_coordinate(feed, 1)}"
            )
        else:
            lines.append(generate_linear_move(x=segment.end[0], y=segment.end[1], z=z, feed=feed))
    return lines


def generate_circle_lap(cut_radius: float, feed_rate: float, approach_angle: float = 90) -> str:
    """
    One flat lap of a circle, starting and ending at the profile start. Used
    by the ramp and plunge circle cuts.

    Args:
        cut_radius: Radius of the toolpath
        feed_rate: Feed rate for the lap
        approach_angle: Where on the circle the lap starts, in degrees (0=top, 90=right)

    Returns:
        G-code command string
    """
    math_angle = _user_angle_to_math_angle(approach_angle)
    return (
        f"G02 I{format_coordinate(-cut_radius * math.cos(math_angle))} "
        f"J{format_coordinate(-cut_radius * math.sin(math_angle))} "
        f"F{format_coordinate(feed_rate, 1)}"
    )
