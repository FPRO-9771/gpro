"""Ramp along the cut profile: the tool descends while it traces the shape.

Instead of entering somewhere else and travelling to the profile, the tool
starts on the profile and goes down as it goes round. It never leaves the
channel it is cutting, so the entry is the same for interior and exterior
cuts and cannot run into anything beside the cut.

A circle is cut as laps that each drop a little (a helix on the cut circle),
one pass depth per pass, followed by one flat lap at full depth that removes
the slope left by the last pass.

The slope is never steeper than the ramp angle. A lap of a big circle is
long, so one lap takes a whole pass depth at a very shallow angle. A lap of
a small circle is short, so a pass takes several laps.
"""
import math
from typing import List

from .gcode_format import format_coordinate
from .lead_in import _user_angle_to_math_angle


def calculate_circle_ramp_laps(cut_radius: float, pass_depth: float, ramp_angle: float) -> int:
    """
    Number of laps a circle needs to go down one pass depth.

    Args:
        cut_radius: Radius of the toolpath
        pass_depth: Depth to descend (positive value)
        ramp_angle: Steepest slope allowed, in degrees

    Returns:
        Number of full laps (at least 1)
    """
    if cut_radius <= 0 or pass_depth <= 0 or ramp_angle <= 0:
        return 1
    max_drop_per_lap = 2 * math.pi * cut_radius * math.tan(math.radians(ramp_angle))
    return max(1, math.ceil(pass_depth / max_drop_per_lap - 1e-9))


def calculate_circle_ramp_feed(
    cut_radius: float,
    drop_per_lap: float,
    feed_rate: float,
    plunge_rate: float
) -> float:
    """
    Feed for a descending lap: the cutting feed, held back so that the tool
    never goes down faster than the plunge rate.

    Args:
        cut_radius: Radius of the toolpath
        drop_per_lap: Depth one lap descends (positive value)
        feed_rate: Feed the lap would be cut at if it were flat
        plunge_rate: Fastest the tool may descend

    Returns:
        Feed rate for the lap
    """
    lap_length = math.hypot(2 * math.pi * cut_radius, drop_per_lap)
    if drop_per_lap <= 0 or lap_length <= 0:
        return feed_rate
    return min(feed_rate, plunge_rate * lap_length / drop_per_lap)


def _circle_center_offsets(cut_radius: float, approach_angle: float):
    """I and J from the profile start (at the approach angle) to the circle's center."""
    math_angle = _user_angle_to_math_angle(approach_angle)
    return -cut_radius * math.cos(math_angle), -cut_radius * math.sin(math_angle)


def generate_circle_lap(cut_radius: float, feed_rate: float, approach_angle: float = 90) -> str:
    """
    One flat lap of a circle, starting and ending at the profile start.

    Args:
        cut_radius: Radius of the toolpath
        feed_rate: Feed rate for the lap
        approach_angle: Where on the circle the lap starts, in degrees (0=top, 90=right)

    Returns:
        G-code command string
    """
    i_offset, j_offset = _circle_center_offsets(cut_radius, approach_angle)
    return (
        f"G02 I{format_coordinate(i_offset)} J{format_coordinate(j_offset)} "
        f"F{format_coordinate(feed_rate, 1)}"
    )


def generate_circle_ramp_pass(
    cut_radius: float,
    pass_depth: float,
    ramp_angle: float,
    feed_rate: float,
    plunge_rate: float,
    approach_angle: float = 90
) -> List[str]:
    """
    One pass of a circle cut as descending laps.

    The tool must already be at the profile start, at the depth of the pass
    before. Z is relative, so the same lines serve inline and as a subroutine
    called once per pass (M98 with L). The tool ends at the profile start,
    one pass depth lower.

    Args:
        cut_radius: Radius of the toolpath
        pass_depth: Depth this pass descends (positive value)
        ramp_angle: Steepest slope allowed, in degrees
        feed_rate: Feed the circle is cut at
        plunge_rate: Fastest the tool may descend
        approach_angle: Where on the circle the pass starts, in degrees (0=top, 90=right)

    Returns:
        List of G-code command strings
    """
    laps = calculate_circle_ramp_laps(cut_radius, pass_depth, ramp_angle)
    drop_per_lap = pass_depth / laps
    feed = calculate_circle_ramp_feed(cut_radius, drop_per_lap, feed_rate, plunge_rate)
    i_offset, j_offset = _circle_center_offsets(cut_radius, approach_angle)
    lap = (
        f"G02 X0 Y0 Z{format_coordinate(-drop_per_lap)} "
        f"I{format_coordinate(i_offset)} J{format_coordinate(j_offset)} "
        f"F{format_coordinate(feed, 1)}"
    )
    return ["G91"] + [lap] * laps + ["G90"]
