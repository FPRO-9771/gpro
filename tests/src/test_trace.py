"""Tests for src/utils/trace.py and the circle, hexagon and line cuts built from it."""
import math
import re

import pytest

from src.gcode_generator import GenerationSettings, ToolParams, WebGCodeGenerator
from src.hexagon_generator import calculate_compensated_vertices
from src.utils.trace import (
    TraceSegment,
    calculate_descent_feed,
    calculate_trace_laps,
    generate_circle_lap,
    generate_flat_lap,
    generate_trace_lap,
    generate_trace_pass,
    polygon_start_at_angle,
    reverse_trace,
    trace_length,
)

TOOL = 0.1875
DEPTH = 0.265
WORD = re.compile(r'([A-Z])(-?\d+\.?\d*)')


def settings(**changes):
    values = dict(
        safety_height=0.5, travel_height=0.2, spindle_warmup_seconds=2,
        supports_subroutines=True, supports_canned_cycles=True,
        gcode_base_path='C:\\Mach3\\GCode', max_x=25.0, max_y=32.0,
    )
    values.update(changes)
    return GenerationSettings(**values)


def params():
    return ToolParams(
        spindle_speed=10000, feed_rate=45.0, plunge_rate=8.0,
        pass_depth=0.0675, tool_diameter=TOOL,
    )


def circle(diameter, compensation='interior', x=2.0, y=2.0, **extra):
    return dict(center_x=x, center_y=y, diameter=diameter, compensation=compensation, **extra)


def hexagon(flat_to_flat, compensation='interior', x=2.0, y=2.0, **extra):
    return dict(center_x=x, center_y=y, flat_to_flat=flat_to_flat, compensation=compensation, **extra)


def line(*points, **extra):
    return dict(points=[dict(x=x, y=y) for x, y in points], compensation='none', **extra)


def generate(circles, **setting_changes):
    """The generator after cutting `circles`, and the main program's lines."""
    generator = WebGCodeGenerator(settings(**setting_changes), 'RampTest', DEPTH)
    return generator, generator.generate_circular_gcode(circles, params())


def generate_hexagons(hexagons, **setting_changes):
    generator = WebGCodeGenerator(settings(**setting_changes), 'RampTest', DEPTH)
    return generator, generator.generate_hexagonal_gcode(hexagons, params())


def generate_lines(line_cuts, **setting_changes):
    """Line cuts with the shop's line lead-in set to trace."""
    setting_changes.setdefault('line_lead_in_type', 'trace')
    generator = WebGCodeGenerator(settings(**setting_changes), 'RampTest', DEPTH)
    return generator, generator.generate_line_gcode(line_cuts, params())


def distance_to_outline(point, corners, closed=True):
    """How far a point is from a path of straight lines through `corners`."""
    ends = corners[1:] + (corners[:1] if closed else [])
    best = math.inf
    for (ax, ay), (bx, by) in zip(corners, ends):
        length_squared = (bx - ax) ** 2 + (by - ay) ** 2
        along = ((point[0] - ax) * (bx - ax) + (point[1] - ay) * (by - ay)) / length_squared
        along = min(1, max(0, along))
        best = min(best, math.hypot(point[0] - ax - along * (bx - ax), point[1] - ay - along * (by - ay)))
    return best


def feed_of(line_text):
    return float(re.search(r'F(\d+\.?\d*)', line_text).group(1))


def cutting_moves(generator, lines, rapids=False):
    """
    Run a program and return each feed move as (start, end, centre), where a
    point is (x, y, z) and centre is None for a straight move. With `rapids`,
    rapid moves are returned too.
    """
    moves = []
    position = [0.0, 0.0, 0.0]
    relative = False

    def run(program):
        nonlocal relative
        for line in program:
            words = {letter: float(number) for letter, number in WORD.findall(line.split('(')[0])}
            if line.startswith('M98'):
                number = int(re.search(r'(\d+)\.nc', line).group(1))
                repeats = int(re.search(r'L(\d+)', line).group(1))
                body = generator.subroutines[number].split('\n')
                for _ in range(repeats):
                    run(body)
            elif line == 'G91':
                relative = True
            elif line == 'G90':
                relative = False
            elif line[:3] in ('G00', 'G01', 'G02', 'G03'):
                start = tuple(position)
                for index, axis in enumerate('XYZ'):
                    if axis in words:
                        position[index] = words[axis] + (position[index] if relative else 0)
                if line[:3] != 'G00' or rapids:
                    centre = None
                    if line[:3] in ('G02', 'G03'):
                        centre = (start[0] + words.get('I', 0), start[1] + words.get('J', 0))
                    moves.append((start, tuple(position), centre))

    run(lines)
    return moves


def flat(feed):
    return lambda segment: feed


class TestTraceSegment:

    def test_length_of_a_straight_move(self):
        assert TraceSegment((0, 0), (3, 4)).length == pytest.approx(5)

    def test_length_of_an_arc_depends_on_its_direction(self):
        quarter = TraceSegment((1, 0), (0, 1), center=(0, 0), direction='G03')
        the_long_way = TraceSegment((1, 0), (0, 1), center=(0, 0), direction='G02')
        assert quarter.length == pytest.approx(math.pi / 2)
        assert the_long_way.length == pytest.approx(3 * math.pi / 2)

    def test_an_arc_that_ends_where_it_starts_is_a_full_circle(self):
        circle_segment = TraceSegment((1, 0), (1, 0), center=(0, 0), direction='G02')
        assert circle_segment.is_full_circle
        assert circle_segment.length == pytest.approx(2 * math.pi)

    def test_reversed_swaps_the_ends_and_the_arc_direction(self):
        there = [
            TraceSegment((0, 0), (1, 0)),
            TraceSegment((1, 0), (2, 1), center=(1, 1), direction='G03'),
        ]
        back = reverse_trace(there)
        assert [(segment.start, segment.end) for segment in back] == [((2, 1), (1, 0)), ((1, 0), (0, 0))]
        assert back[0].direction == 'G02'
        assert trace_length(back) == pytest.approx(trace_length(there))


class TestTraceLaps:

    def test_long_lap_takes_one_lap_per_pass(self):
        assert calculate_trace_laps(2 * math.pi * 0.9, 0.0675, 3.0) == 1

    def test_short_lap_takes_more_laps(self):
        # One lap of a 0.05" radius circle may drop 0.0165" at 3 degrees
        assert calculate_trace_laps(2 * math.pi * 0.05, 0.0675, 3.0) == 5

    @pytest.mark.parametrize('length', [0.05, 0.3, 1.5, 6.0, 20.0])
    def test_slope_is_never_steeper_than_the_ramp_angle(self, length):
        laps = calculate_trace_laps(length, 0.0675, 3.0)
        slope = math.degrees(math.atan((0.0675 / laps) / length))
        assert slope <= 3.0 + 1e-6


class TestDescentFeed:

    def test_shallow_move_is_cut_at_the_cutting_feed(self):
        assert calculate_descent_feed(5.65, 0.0675, 36.0, 8.0) == 36.0

    def test_descent_never_exceeds_the_plunge_rate(self):
        feed = calculate_descent_feed(0.314, 0.3, 36.0, 8.0)
        assert feed < 36.0
        assert feed * 0.3 / math.hypot(0.314, 0.3) == pytest.approx(8.0)


class TestPolygonStart:

    SQUARE = [(1, 1), (1, -1), (-1, -1), (-1, 1)]  # Clockwise from top right

    def test_starts_where_the_angle_meets_the_outline(self):
        start, corners = polygon_start_at_angle(self.SQUARE, (0, 0), 90)
        assert start == pytest.approx((1, 0))
        assert corners == [(1, -1), (-1, -1), (-1, 1), (1, 1)]

    def test_an_angle_at_a_corner_starts_on_it(self):
        start, corners = polygon_start_at_angle(self.SQUARE, (0, 0), 135)
        assert start == pytest.approx((1, -1))
        assert corners[-1] == (1, -1)


class TestTraceLap:

    SQUARE = [
        TraceSegment((0, 0), (1, 0)), TraceSegment((1, 0), (1, 1)),
        TraceSegment((1, 1), (0, 1)), TraceSegment((0, 1), (0, 0)),
    ]

    def test_lap_goes_down_steadily_and_ends_where_it_started(self):
        lines = generate_trace_lap(self.SQUARE, 0.04, flat(36.0), 8.0)
        assert lines == [
            'G01 X1.0000 Y0.0000 Z-0.0100 F36.0', 'G01 X0.0000 Y1.0000 Z-0.0100 F36.0',
            'G01 X-1.0000 Y0.0000 Z-0.0100 F36.0', 'G01 X0.0000 Y-1.0000 Z-0.0100 F36.0',
        ]

    def test_moves_add_up_exactly_however_they_round(self):
        # Thirds of an inch don't fit in four decimal places
        triangle = [
            TraceSegment((0, 0), (1 / 3, 2 / 3)), TraceSegment((1 / 3, 2 / 3), (2 / 3, 1 / 3)),
            TraceSegment((2 / 3, 1 / 3), (0, 0)),
        ]
        lines = generate_trace_lap(triangle, 0.05, flat(36.0), 8.0)
        for axis in 'XY':
            moved = sum(float(re.search(rf'{axis}(-?[\d.]+)', text).group(1)) for text in lines)
            assert moved == pytest.approx(0, abs=1e-9)
        dropped = sum(float(re.search(r'Z(-?[\d.]+)', text).group(1)) for text in lines)
        assert dropped == pytest.approx(-0.05, abs=1e-9)

    def test_a_circle_is_one_arc_back_to_where_it_started(self):
        circle_segment = [TraceSegment((2.5, 2), (2.5, 2), center=(2, 2), direction='G02')]
        lines = generate_trace_lap(circle_segment, 0.0135, flat(36.0), 8.0)
        assert lines == ['G02 X0 Y0 Z-0.0135 I-0.5000 J0.0000 F36.0']

    def test_closed_pass_repeats_its_lap(self):
        lines = generate_trace_pass(self.SQUARE, 0.08, 2, flat(36.0), 8.0)
        assert lines[0] == 'G91' and lines[-1] == 'G90'
        assert lines[1:5] == lines[5:9]

    def test_open_pass_goes_there_and_back(self):
        path = [TraceSegment((0, 0), (2, 0))]
        lines = generate_trace_pass(path, 0.06, 3, flat(36.0), 8.0, closed=False)
        assert [text.split()[1] for text in lines[1:-1]] == ['X2.0000', 'X-2.0000', 'X2.0000']
        from_end = generate_trace_pass(path, 0.06, 1, flat(36.0), 8.0, closed=False, from_end=True)
        assert from_end[1].startswith('G01 X-2.0000 ')

    def test_flat_lap_is_absolute_and_has_no_z(self):
        assert generate_flat_lap(self.SQUARE[:2], flat(36.0)) == [
            'G01 X1.0000 Y0.0000 F36.0', 'G01 X1.0000 Y1.0000 F36.0']

    def test_flat_circle_lap(self):
        assert generate_circle_lap(0.5, 36.0) == 'G02 I-0.5000 J-0.0000 F36.0'


class TestCirclesTraceTheirLine:

    @pytest.mark.parametrize('subroutines', [True, False])
    @pytest.mark.parametrize('compensation', ['interior', 'exterior'])
    @pytest.mark.parametrize('diameter', [0.205, 0.5, 2.0, 3.25, 6.0])
    def test_every_cutting_move_stays_on_the_cut_circle(self, diameter, compensation, subroutines):
        offset = -TOOL / 2 if compensation == 'interior' else TOOL / 2
        cut_radius = diameter / 2 + offset
        generator, lines = generate(
            [circle(diameter, compensation)], supports_subroutines=subroutines)

        moves = cutting_moves(generator, lines)
        assert moves
        for start, end, centre in moves:
            assert centre == pytest.approx((2.0, 2.0), abs=1e-3)
            for x, y, _ in (start, end):
                assert math.hypot(x - 2.0, y - 2.0) == pytest.approx(cut_radius, abs=1e-3)
        assert generator.warnings == []

    def test_reaches_full_depth_and_finishes_with_a_flat_lap(self):
        generator, lines = generate([circle(2.0)])
        moves = cutting_moves(generator, lines)

        depths = [end[2] for _, end, _ in moves]
        assert depths[:-1] == sorted(depths[:-1], reverse=True)
        # The flat lap ends at exactly full depth, taking up what rounding left
        last_start, last_end, _ = moves[-1]
        assert last_start[2] == pytest.approx(-DEPTH, abs=1e-3)
        assert last_end[2] == pytest.approx(-DEPTH, abs=1e-9)
        assert lines[-2] == 'G02 Z-0.2650 I-0.9062 J0.0000 F36.0'
        assert len(moves) == 5  # four passes of one lap, then the flat lap

    def test_first_pass_is_slower_and_inline_and_the_rest_share_a_subroutine(self):
        generator, lines = generate([circle(2.0), circle(2.0, x=6.0)])
        assert len(generator.subroutines) == 1
        assert sum('M98' in line and line.endswith('L3') for line in lines) == 2
        assert 'F25.2' in next(line for line in lines if line.startswith('G02'))
        assert 'F36.0' in generator.subroutines[1100]

    def test_no_first_pass_reduction_runs_every_pass_from_the_subroutine(self):
        generator, lines = generate([circle(2.0)], first_pass_feed_factor=1.0)
        assert sum(line.endswith('L4') for line in lines) == 1

    def test_starts_on_the_profile_at_the_approach_angle(self):
        manual = circle(2.0, lead_in_mode='manual', lead_in_type='trace', lead_in_approach_angle=0)
        _, lines = generate([manual])
        assert lines[0] == 'G00 X2.0000 Y2.9062 Z0.2000'

    def test_hold_time_dwells_once_before_cutting(self):
        _, lines = generate([circle(2.0, hold_time=1.5)])
        assert lines[2] == 'G04 P1500'
        assert sum(line.startswith('G04') for line in lines) == 1

    def test_circle_no_bigger_than_the_tool_plunges_with_a_warning(self):
        generator, lines = generate([circle(TOOL)])
        assert any('plunging' in warning for warning in generator.warnings)
        assert not any('X0 Y0 Z' in line for line in lines)


class TestCirclesAreCutInTheOrderGiven:

    def test_a_circle_with_its_own_lead_in_does_not_jump_the_queue(self):
        plunged = circle(3.25, 'exterior', lead_in_mode='manual', lead_in_type='none')
        _, lines = generate([circle(2.0), plunged])
        starts = [line for line in lines if line.startswith('G00 X')]
        assert starts == ['G00 X2.9062 Y2.0000 Z0.2000', 'G00 X3.7188 Y2.0000 Z0.2000']

    def test_ramp_circles_share_a_subroutine_by_size(self):
        generator, lines = generate(
            [circle(1.0), circle(2.0), circle(1.0, x=6.0)], circle_lead_in_type='ramp')
        calls = [re.search(r'(\d+)\.nc', line).group(1) for line in lines if 'M98' in line]
        assert calls == ['1100', '1101', '1100']
        assert len(generator.subroutines) == 2


def descends_gently(generator, lines):
    """True if no cutting move is steeper than the ramp angle (3 degrees)."""
    for start, end, centre in cutting_moves(generator, lines):
        drop = start[2] - end[2]
        if centre is None and drop > 1e-6:
            run = math.hypot(end[0] - start[0], end[1] - start[1])
            # Rounding to four places can tip a short move a hair over
            if drop / run > math.tan(math.radians(3.0)) + 2e-3:
                return False
    return True


class TestHexagonsTraceTheirLine:

    @pytest.mark.parametrize('subroutines', [True, False])
    @pytest.mark.parametrize('compensation', ['interior', 'exterior'])
    @pytest.mark.parametrize('flat_to_flat', [0.25, 0.5, 1.0, 3.0])
    def test_every_cutting_move_stays_on_the_hexagon(self, flat_to_flat, compensation, subroutines):
        corners = calculate_compensated_vertices(2.0, 2.0, flat_to_flat, TOOL, compensation)
        generator, lines = generate_hexagons(
            [hexagon(flat_to_flat, compensation)], supports_subroutines=subroutines)

        moves = cutting_moves(generator, lines)
        assert moves
        for start, end, centre in moves:
            assert centre is None
            assert distance_to_outline(start, corners) < 1e-3
            assert distance_to_outline(end, corners) < 1e-3
        assert descends_gently(generator, lines)
        assert generator.warnings == []

    def test_reaches_full_depth_and_finishes_with_a_flat_lap(self):
        generator, lines = generate_hexagons([hexagon(3.0)])
        moves = cutting_moves(generator, lines)

        depths = [end[2] for _, end, _ in moves]
        assert depths[:-7] == sorted(depths[:-7], reverse=True)
        # Seven moves a lap: from the middle of a flat, round six corners, back
        assert len(moves) == 7 * 5
        assert all(start[2] == pytest.approx(-DEPTH, abs=1e-3) for start, _, _ in moves[-7:])
        assert all(end[2] == pytest.approx(-DEPTH, abs=1e-9) for _, end, _ in moves[-7:])
        assert moves[-1][1][:2] == pytest.approx(moves[0][0][:2], abs=1e-4)

    def test_starts_in_the_middle_of_the_right_hand_flat(self):
        _, lines = generate_hexagons([hexagon(1.0, 'none')])
        assert lines[0] == 'G00 X2.5000 Y2.0000 Z0.2000'

    def test_starts_where_the_approach_angle_meets_the_hexagon(self):
        from_top = hexagon(1.0, 'none', lead_in_mode='manual', lead_in_type='trace',
                           lead_in_approach_angle=0)
        _, lines = generate_hexagons([from_top])
        # A point-up hexagon has a corner at the top
        assert lines[0] == 'G00 X2.0000 Y2.5774 Z0.2000'

    def test_hexagons_of_one_size_share_a_subroutine_wherever_they_are(self):
        generator, lines = generate_hexagons([hexagon(1.0), hexagon(1.0, x=6.0, y=4.0)])
        assert len(generator.subroutines) == 1
        assert sum('M98' in text and text.endswith('L3') for text in lines) == 2

    def test_first_pass_is_slower_and_inline(self):
        generator, lines = generate_hexagons([hexagon(3.0)])
        assert feed_of(next(text for text in lines if text.startswith('G01'))) == 31.5
        assert feed_of(generator.subroutines[1200].split('\n')[1]) == 45.0

    def test_hold_time_dwells_once_before_cutting(self):
        _, lines = generate_hexagons([hexagon(1.0, hold_time=1.5)])
        assert lines[2] == 'G04 P1500'
        assert sum(text.startswith('G04') for text in lines) == 1

    def test_hexagon_no_bigger_than_the_tool_plunges_with_a_warning(self):
        generator, lines = generate_hexagons([hexagon(TOOL)])
        assert any('plunging' in warning for warning in generator.warnings)

    def test_ramp_and_plunge_hexagons_are_cut_as_before(self):
        generator, lines = generate_hexagons([hexagon(1.0)], hexagon_lead_in_type='ramp')
        corners = calculate_compensated_vertices(2.0, 2.0, 1.0, TOOL, 'interior')
        assert lines[0] != f'G00 X{corners[0][0]:.4f} Y{corners[0][1]:.4f} Z0.2000'  # From beside
        _, lines = generate_hexagons([hexagon(1.0)], hexagon_lead_in_type='none')
        assert lines[0] == f'G00 X{corners[0][0]:.4f} Y{corners[0][1]:.4f} Z0.2000'


class TestLinesTraceTheirLine:

    LONG = [(1, 1), (4, 1), (4, 2)]     # Two traverses a pass: there and back
    SHORT = [(1, 1), (1.5, 1)]          # Three traverses a pass

    @staticmethod
    def deepest_bite(points, moves):
        """
        The most the tool ever cuts down into at once, anywhere along a path
        of straight legs: how far below the floor left by earlier moves it goes.
        """
        floor = {}
        deepest = 0.0
        for start, end, _ in moves:
            for step in range(41):
                fraction = step / 40
                x, y, z = (start[i] + fraction * (end[i] - start[i]) for i in range(3))
                # Where along the path this is, to the nearest hundredth of an inch
                along, best = 0.0, math.inf
                travelled = 0.0
                for a, b in zip(points, points[1:]):
                    length = math.dist(a, b)
                    t = ((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / length ** 2
                    t = min(1, max(0, t))
                    off = math.hypot(x - a[0] - t * (b[0] - a[0]), y - a[1] - t * (b[1] - a[1]))
                    if off < best:
                        along, best = travelled + t * length, off
                    travelled += length
                key = round(along, 2)
                deepest = max(deepest, floor.get(key, 0.0) - z)
                floor[key] = min(floor.get(key, 0.0), z)
        return deepest

    def test_one_traverse_a_pass_would_bite_two_pass_depths_at_the_ends(self):
        """What deepest_bite is there to catch: down a pass depth going, another coming back."""
        there_and_back = [((1, 1, 0.0), (3, 1, -0.1), None), ((3, 1, -0.1), (1, 1, -0.2), None)]
        assert self.deepest_bite([(1, 1), (3, 1)], there_and_back) == pytest.approx(0.2, abs=0.01)

    def test_an_open_path_takes_at_least_two_traverses_a_pass(self):
        assert calculate_trace_laps(10.0, 0.0675, 3.0, closed=False) == 2
        assert calculate_trace_laps(10.0, 0.0675, 3.0, closed=True) == 1
        assert calculate_trace_laps(0.5, 0.0675, 3.0, closed=False) == 3

    def test_many_short_laps_still_end_at_exactly_full_depth(self):
        """Each lap's drop is rounded to four places: they must not add up to a skin left uncut."""
        generator, lines = generate_lines([line((1, 1), (1.25, 1))], supports_subroutines=False)
        moves = cutting_moves(generator, lines)

        assert len(moves) > 20
        assert moves[-1][0][2] == pytest.approx(-DEPTH, abs=2.5e-4)
        assert moves[-1][1][2] == pytest.approx(-DEPTH, abs=1e-9)

    @pytest.mark.parametrize('subroutines', [True, False])
    @pytest.mark.parametrize('first_pass_feed_factor', [0.7, 1.0])
    @pytest.mark.parametrize('points', [LONG, SHORT, [(1, 1), (3, 1)]])
    def test_an_open_path_is_traced_there_and_back(self, points, first_pass_feed_factor, subroutines):
        generator, lines = generate_lines(
            [line(*points)], supports_subroutines=subroutines,
            first_pass_feed_factor=first_pass_feed_factor)

        moves = cutting_moves(generator, lines)
        position = (*points[0], 0.0)
        for start, end, centre in moves:
            # Every move carries on from the last: the tool never lifts or jumps
            assert start == pytest.approx(position, abs=1e-3)
            assert distance_to_outline(end, points, closed=False) < 1e-3
            position = end
        assert descends_gently(generator, lines)
        assert moves[-1][1][2] == pytest.approx(-DEPTH, abs=1e-9)
        assert self.deepest_bite(points, moves) <= DEPTH / 4 + 1e-3

        # It ends with the whole path at full depth, from one end to the other
        flat_lap = [move for move in moves if move[0][2] == pytest.approx(-DEPTH, abs=1e-3)]
        assert flat_lap == moves[-len(flat_lap):]
        ends = sorted([flat_lap[0][0][:2], flat_lap[-1][1][:2]])
        for end, expected in zip(ends, sorted([points[0], points[-1]])):
            assert end == pytest.approx(expected, abs=1e-3)

    def test_a_short_path_takes_several_traverses_a_pass(self):
        generator, lines = generate_lines([line(*self.SHORT)], supports_subroutines=False)
        moves = cutting_moves(generator, lines)
        assert len(moves) == 4 * 3 + 1  # Four passes of three traverses, and the flat one

    def test_a_closed_path_is_lapped_like_a_hexagon(self):
        square = [(1, 1), (3, 1), (3, 3), (1, 3), (1, 1)]
        generator, lines = generate_lines([line(*square)])
        moves = cutting_moves(generator, lines)

        for start, end, _ in moves:
            assert distance_to_outline(end, square[:-1]) < 1e-3
        # Four passes of one lap, and the flat lap
        laps = [end for _, end, _ in moves if end[:2] == pytest.approx((1, 1), abs=1e-3)]
        assert len(laps) == 5
        assert len(generator.subroutines) == 1
        flat_lap = [move for move in moves if move[0][2] == pytest.approx(-DEPTH, abs=1e-3)]
        assert flat_lap == moves[-len(flat_lap):]
        assert sum(math.dist(start[:2], end[:2]) for start, end, _ in flat_lap) == pytest.approx(8, abs=1e-3)

    def test_arcs_go_down_too_and_keep_their_centre(self):
        slot = [dict(x=1, y=1), dict(x=3, y=1),
                dict(x=3, y=2, line_type='arc', arc_center_x=3, arc_center_y=1.5, arc_direction='ccw'),
                dict(x=1, y=2),
                dict(x=1, y=1, line_type='arc', arc_center_x=1, arc_center_y=1.5, arc_direction='ccw')]
        generator, lines = generate_lines([dict(points=slot, compensation='none')])

        arcs = [move for move in cutting_moves(generator, lines) if move[2]]
        assert len(arcs) == 2 * 5
        for start, end, centre in arcs:
            assert centre in (pytest.approx((3, 1.5), abs=1e-3), pytest.approx((1, 1.5), abs=1e-3))
            assert math.dist(start[:2], centre) == pytest.approx(0.5, abs=1e-3)
            assert math.dist(end[:2], centre) == pytest.approx(0.5, abs=1e-3)
        assert all('G03' in text for text in generator.subroutines[1300].split('\n') if ' I' in text)

    def test_a_path_can_trace_while_the_shop_ramps(self):
        own = line(*self.LONG, lead_in_mode='manual', lead_in_type='trace')
        _, lines = generate_lines([own], line_lead_in_type='ramp')
        assert lines[0] == 'G00 X1.0000 Y1.0000 Z0.2000'

    def test_copies_of_a_path_share_a_subroutine(self):
        generator, lines = generate_lines([line((1, 1), (3, 1)), line((1, 2), (3, 2))])
        assert len(generator.subroutines) == 1
