"""Shapes made mostly of arcs are cut on the right side, whichever way they are drawn.

A cutout made of two big arcs came out 1/4" too big: with only two points it has
no area between its points, so the engine took a clockwise one for counter-clockwise.
"""
import math

import pytest

from src.utils.lead_in import calculate_line_lead_in_point
from src.utils.tool_compensation import calculate_path_winding, compensate_line_path

START, TOP = (3, 1), (3, 5)
LEFT, RIGHT = (2, 3), (4, 3)   # centres of two overlapping circles through both points
RADIUS = math.hypot(1, 2)


def two_circles(direction):
    """The outline of two overlapping circles, like a figure of eight."""
    def arc(to, centre):
        return {'x': to[0], 'y': to[1], 'line_type': 'arc', 'arc_center_x': centre[0],
                'arc_center_y': centre[1], 'arc_direction': direction}
    first, second = (LEFT, RIGHT) if direction == 'cw' else (RIGHT, LEFT)
    return [{'x': START[0], 'y': START[1], 'line_type': 'start'}, arc(TOP, first), arc(START, second)]


def rounded_square(direction):
    """All four sides bulge out as shallow arcs."""
    corners = [(0, 0), (4, 0), (4, 4), (0, 4), (0, 0)]
    centres = [(2, 5), (-1, 2), (2, -1), (5, 2)]
    if direction == 'cw':
        corners, centres = corners[::-1], centres[::-1]
    return [{'x': 0, 'y': 0, 'line_type': 'start'}] + [
        {'x': x, 'y': y, 'line_type': 'arc', 'arc_center_x': cx, 'arc_center_y': cy,
         'arc_direction': direction} for (x, y), (cx, cy) in zip(corners[1:], centres)]


@pytest.mark.parametrize('shape', [two_circles, rounded_square])
def test_direction_comes_from_the_curves(shape):
    assert calculate_path_winding(shape('ccw')) > 0
    assert calculate_path_winding(shape('cw')) == pytest.approx(-calculate_path_winding(shape('ccw')))


def test_area_of_two_overlapping_circles():
    half = math.atan2(2, 1)   # each circle loses the slice the other covers
    slice_area = RADIUS ** 2 * (half - math.sin(2 * half) / 2)
    assert calculate_path_winding(two_circles('ccw')) == pytest.approx(
        2 * (math.pi * RADIUS ** 2 - slice_area))


@pytest.mark.parametrize('direction', ['cw', 'ccw'])
@pytest.mark.parametrize('side, change', [('interior', -.125), ('exterior', .125)])
def test_the_tool_runs_on_the_side_asked_for(direction, side, change):
    tool = compensate_line_path(two_circles(direction), .25, side)
    radii = {round(math.hypot(point['x'] - point['arc_center_x'], point['y'] - point['arc_center_y']), 4)
             for point in tool if point.get('line_type') == 'arc'}
    assert radii == {round(RADIUS + change, 4)}


def test_a_ramp_starts_in_the_waste_whichever_way_it_is_drawn():
    for direction in ('cw', 'ccw'):
        x, y = calculate_line_lead_in_point(two_circles(direction), .5, 'interior')
        assert min(math.dist((x, y), LEFT), math.dist((x, y), RIGHT)) < RADIUS
