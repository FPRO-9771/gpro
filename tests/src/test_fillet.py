"""Tests for rounded corners on a path (src/utils/fillet.py)."""
import math

import pytest

from src.utils.fillet import round_corners
from src.utils.tool_compensation import compensate_line_path, find_tight_corners
from src.utils.validators import validate_arc_geometry


def path(*points):
    """Engine points from (x, y) or (x, y, corner_radius) tuples."""
    result = []
    for index, (x, y, *radius) in enumerate(points):
        point = {'x': x, 'y': y, 'line_type': 'start' if index == 0 else 'straight'}
        if radius:
            point['corner_radius'] = radius[0]
        result.append(point)
    return result


def at(point):
    return pytest.approx((point['x'], point['y']))


class TestRoundCorners:

    def test_path_without_radii_is_unchanged(self):
        points = path((0, 0), (4, 0), (4, 3))
        rounded = round_corners(points)

        assert rounded.points == points
        assert rounded.sources == [0, 1, 2]
        assert rounded.problems == []

    def test_square_corner_left_turn(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, 3)))

        start, tangent, arc, end = rounded.points
        assert at(tangent) == (3.5, 0)
        assert tangent['line_type'] == 'straight'
        assert at(arc) == (4, 0.5)
        assert arc['line_type'] == 'arc'
        assert (arc['arc_center_x'], arc['arc_center_y']) == pytest.approx((3.5, 0.5))
        assert arc['arc_direction'] == 'ccw'
        assert at(end) == (4, 3)
        assert rounded.sources == [0, 1, 1, 2]
        assert rounded.problems == []
        assert all('corner_radius' not in point for point in rounded.points)

    def test_square_corner_right_turn_is_clockwise(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, -3)))

        arc = rounded.points[2]
        assert at(arc) == (4, -0.5)
        assert (arc['arc_center_x'], arc['arc_center_y']) == pytest.approx((3.5, -0.5))
        assert arc['arc_direction'] == 'cw'

    @pytest.mark.parametrize('end', [(6, 2), (2, 2), (5, -4)])  # Obtuse, acute, right turn
    def test_arc_meets_both_lines_smoothly(self, end):
        radius = 0.25
        rounded = round_corners(path((0, 0), (4, 0, radius), end))

        _, tangent, arc, _ = rounded.points
        center = (arc['arc_center_x'], arc['arc_center_y'])
        assert math.dist(center, (tangent['x'], tangent['y'])) == pytest.approx(radius)
        assert math.dist(center, (arc['x'], arc['y'])) == pytest.approx(radius)
        # Tangent: the radius to each end is square to the line it meets
        assert center[0] == pytest.approx(tangent['x'])
        out = (end[0] - 4, end[1])
        assert (arc['x'] - center[0]) * out[0] + (arc['y'] - center[1]) * out[1] == pytest.approx(0)
        assert validate_arc_geometry(rounded.points) == []

    def test_straight_on_has_no_corner(self):
        rounded = round_corners(path((0, 0), (2, 0, 0.5), (4, 0)))

        assert [at(point) for point in rounded.points] == [(0, 0), (2, 0), (4, 0)]
        assert rounded.problems == []

    def test_closed_path_rounds_every_corner(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, 3, 0.5), (0, 3, 0.5), (0, 0, 0.5)))

        assert rounded.problems == []
        assert [point['line_type'] for point in rounded.points] == [
            'start', 'straight', 'arc', 'straight', 'arc', 'straight', 'arc', 'straight', 'arc']
        # It starts and ends where the closing corner's arc ends
        assert at(rounded.points[0]) == (0.5, 0)
        assert at(rounded.points[-1]) == (0.5, 0)
        assert at(rounded.points[-2]) == (0, 0.5)
        assert rounded.sources == [0, 1, 1, 2, 2, 3, 3, 4, 4]
        assert validate_arc_geometry(rounded.points) == []

    def test_closing_corner_radius_may_be_on_the_first_point(self):
        on_first = round_corners(path((0, 0, 0.5), (4, 0), (4, 3), (0, 0)))
        on_last = round_corners(path((0, 0), (4, 0), (4, 3), (0, 0, 0.5)))

        assert on_first.problems == []
        assert on_first.points == on_last.points

    def test_corners_that_use_a_whole_line_make_a_slot(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, 1, 0.5), (0, 1, 0.5), (0, 0, 0.5)))

        assert rounded.problems == []
        # No straight move between the two arcs at each end
        assert [point['line_type'] for point in rounded.points] == [
            'start', 'straight', 'arc', 'arc', 'straight', 'arc', 'arc']

    def test_rounded_path_can_be_compensated(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, 3, 0.5), (0, 3, 0.5), (0, 0, 0.5)))

        outside = compensate_line_path(rounded.points, 0.25, 'exterior')

        arcs = [point for point in outside if point['line_type'] == 'arc']
        assert len(arcs) == 4
        assert validate_arc_geometry(outside) == []
        assert min(point['x'] for point in outside) == pytest.approx(-0.125)

    def test_corner_tighter_than_the_tool_is_cut_sharp_from_inside(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.05), (4, 3, 0.5), (0, 3, 0.5), (0, 0, 0.5)))

        assert find_tight_corners(rounded.points, 0.25, 'interior') == [2]
        assert find_tight_corners(rounded.points, 0.25, 'exterior') == []
        assert find_tight_corners(rounded.points, 0.25, 'none') == []
        inside = compensate_line_path(rounded.points, 0.25, 'interior')

        # The tool turns on the spot, its own radius in from both edges
        assert sum(point['line_type'] == 'arc' for point in inside) == 3
        assert any(at(point) == (3.875, 0.125) for point in inside)
        assert validate_arc_geometry(inside) == []

    def test_radius_equal_to_the_tools_is_cut_sharp_from_inside(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.125), (4, 3), (0, 3), (0, 0)))

        inside = compensate_line_path(rounded.points, 0.25, 'interior')

        assert all(point['line_type'] != 'arc' for point in inside)
        assert any(at(point) == (3.875, 0.125) for point in inside)

    def test_tight_closing_corner_is_cut_sharp_from_inside(self):
        rounded = round_corners(path((0, 0), (4, 0), (4, 3), (0, 3), (0, 0, 0.05)))

        assert find_tight_corners(rounded.points, 0.25, 'interior') == [len(rounded.points) - 1]
        inside = compensate_line_path(rounded.points, 0.25, 'interior')

        assert all(point['line_type'] != 'arc' for point in inside)
        assert at(inside[0]) == (0.125, 0.125)
        assert at(inside[-1]) == (0.125, 0.125)

    def test_tight_corner_on_a_clockwise_path(self):
        rounded = round_corners(path((0, 0), (0, 3, 0.05), (4, 3), (4, 0), (0, 0)))

        assert find_tight_corners(rounded.points, 0.25, 'interior') == [2]
        assert find_tight_corners(rounded.points, 0.25, 'exterior') == []

    def test_inward_corner_is_tight_from_outside(self):
        # An L: the corner at (2, 2) turns the other way from the rest
        rounded = round_corners(path((0, 0), (4, 0), (4, 2), (2, 2, 0.05), (2, 4), (0, 4), (0, 0)))

        assert find_tight_corners(rounded.points, 0.25, 'interior') == []
        assert find_tight_corners(rounded.points, 0.25, 'exterior') == [4]

    def test_radius_too_big_for_the_line(self):
        rounded = round_corners(path((0, 0), (1, 0, 2), (1, 5)))

        assert [at(point) for point in rounded.points] == [(0, 0), (1, 0), (1, 5)]
        [(index, message)] = rounded.problems
        assert index == 1
        assert 'too big' in message and '1.000" long' in message

    def test_neighbouring_corners_too_big_together(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.6), (4, 1, 0.6), (0, 1)))

        assert [index for index, _ in rounded.problems] == [1, 2]
        assert 'rounded corner next to it' in rounded.problems[0][1]
        assert len(rounded.points) == 4

    def test_corner_that_fits_is_not_blamed_for_its_neighbour(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.25), (4, 2, 3), (0, 2)))

        assert [index for index, _ in rounded.problems] == [2]
        assert [point['line_type'] for point in rounded.points] == ['start', 'straight', 'arc', 'straight', 'straight']

    def test_end_of_an_open_path_has_no_corner(self):
        rounded = round_corners(path((0, 0, 0.5), (4, 0), (4, 3, 0.5)))

        assert [index for index, _ in rounded.problems] == [0, 2]
        assert 'end of the path' in rounded.problems[0][1]
        assert len(rounded.points) == 3

    def test_corner_beside_an_arc_is_not_rounded(self):
        points = path((0, 0), (4, 0, 0.5))
        points.append({'x': 4, 'y': 2, 'line_type': 'arc', 'arc_center_x': 4, 'arc_center_y': 1})

        rounded = round_corners(points)

        assert len(rounded.points) == 3
        assert 'two straight lines' in rounded.problems[0][1]

    def test_path_that_doubles_back(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (1, 0)))

        assert 'doubles back' in rounded.problems[0][1]

    def test_point_on_top_of_its_neighbour(self):
        rounded = round_corners(path((0, 0), (4, 0, 0.5), (4, 0)))

        assert 'same place' in rounded.problems[0][1]

    def test_empty_and_single_point_paths(self):
        assert round_corners([]).points == []
        assert round_corners(path((1, 1))).points == path((1, 1))
