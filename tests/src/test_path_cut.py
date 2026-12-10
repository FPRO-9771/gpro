"""Tests for ramp and plunge cuts (_generate_path_cut), replaying the generated program."""
import pytest

from src.gcode_generator import WebGCodeGenerator
from tests.src.test_trace import DEPTH, cutting_moves, distance_to_outline, line, params, settings

PASSES = 4  # DEPTH at the pass depth of params()
BENT = [(1, 1), (4, 1), (4, 2)]
SLOT = [(1, 1), (4, 1)]
SQUARE = [(1, 1), (3, 1), (3, 3), (1, 3), (1, 1)]


def cut(points, lead_in, subroutines=True, first_pass_feed_factor=0.7, **extra):
    """The generator after cutting one path with the shop's line lead-in, and the main program."""
    generator = WebGCodeGenerator(
        settings(line_lead_in_type=lead_in, supports_subroutines=subroutines,
                 first_pass_feed_factor=first_pass_feed_factor),
        'PathCutTest', DEPTH)
    generator.set_lead_in_distance(params())
    return generator, generator.generate_line_gcode([line(*points, **extra)], params())


def xy(point):
    return point[0], point[1]


def flat_moves_by_depth(moves):
    """The (start, end) of every move that stays at one depth, by that depth."""
    by_depth = {}
    for start, end, _ in moves:
        if start[2] == pytest.approx(end[2]):
            by_depth.setdefault(round(end[2], 3), []).append((xy(start), xy(end)))
    return by_depth


EVERY_WAY = pytest.mark.parametrize('lead_in', ['ramp', 'none'])
EVERY_MACHINE = pytest.mark.parametrize('subroutines', [True, False])


@EVERY_WAY
@EVERY_MACHINE
@pytest.mark.parametrize('first_pass_feed_factor', [0.7, 1.0])
@pytest.mark.parametrize('points', [SLOT, BENT])
class TestOpenPaths:
    """An open path ends away from where it starts, so each pass after the first
    has to get the tool back there. Once, nothing did."""

    def test_every_pass_cuts_the_whole_path(self, points, lead_in, subroutines, first_pass_feed_factor):
        generator, lines = cut(points, lead_in, subroutines, first_pass_feed_factor)
        by_depth = flat_moves_by_depth(cutting_moves(generator, lines))

        assert len(by_depth) == PASSES
        assert min(by_depth) == pytest.approx(-DEPTH, abs=0.001)
        for depth, moves in by_depth.items():
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                for step in range(51):
                    point = (ax + (bx - ax) * step / 50, ay + (by - ay) * step / 50)
                    assert any(
                        start != end and distance_to_outline(point, [start, end], closed=False) < 0.001
                        for start, end in moves
                    ), f"{point} is not cut at {depth}"

    def test_the_tool_never_leaves_the_path_and_its_lead_in(
            self, points, lead_in, subroutines, first_pass_feed_factor):
        generator, lines = cut(points, lead_in, subroutines, first_pass_feed_factor)
        moves = cutting_moves(generator, lines)
        # Where the tool comes down from: the lead-in point of a ramp, the path's start otherwise
        entry = xy(moves[0][0])
        allowed = points if entry == pytest.approx(points[0]) else [entry] + points

        for start, end, _ in moves:
            middle = ((start[0] + end[0]) / 2, (start[1] + end[1]) / 2)
            for point in (xy(start), middle, xy(end)):
                assert distance_to_outline(point, allowed, closed=False) < 0.001, (start, end)

    def test_the_tool_only_goes_down_at_the_entry(
            self, points, lead_in, subroutines, first_pass_feed_factor):
        generator, lines = cut(points, lead_in, subroutines, first_pass_feed_factor)
        moves = cutting_moves(generator, lines)
        entry = xy(moves[0][0])
        descents = [(start, end) for start, end, _ in moves if end[2] < start[2] - 1e-9]

        assert len(descents) == PASSES
        for start, end in descents:
            assert xy(start) == pytest.approx(entry)
            assert xy(end) == pytest.approx(points[0])
            assert start[2] - end[2] == pytest.approx(DEPTH / PASSES, abs=0.0001)


class TestOpenPathPrograms:

    def test_a_ramp_starts_beside_the_path_and_a_plunge_on_it(self):
        ramp = cutting_moves(*cut(BENT, 'ramp'))
        plunge = cutting_moves(*cut(BENT, 'none'))

        assert xy(ramp[0][0]) == pytest.approx((1 - 1.288, 1), abs=0.001)
        assert xy(plunge[0][0]) == (1, 1)

    def test_the_last_pass_ends_at_the_end_of_the_path(self):
        for lead_in in ('ramp', 'none'):
            generator, lines = cut(BENT, lead_in)
            assert xy(cutting_moves(generator, lines)[-1][1]) == (4, 2)
            assert lines[-1] == 'G00 Z0.5000'

    def test_the_first_pass_is_inline_and_the_rest_are_one_subroutine(self):
        generator, lines = cut(BENT, 'ramp')

        assert [line for line in lines if line.startswith('M98')] == [
            'M98 (-C:\\Mach3\\GCode\\PathCutTest\\1300.nc) L3']
        assert list(generator.subroutines) == [1300]
        assert 'M98' not in ''.join(cut(BENT, 'ramp', subroutines=False)[1])

    def test_going_back_is_not_slowed_for_corners(self):
        generator, _ = cut(BENT, 'none')
        subroutine = generator.subroutines[1300].split('\n')
        back, there = subroutine[:subroutine.index('G91')], subroutine[subroutine.index('G90') + 1:-2]

        assert back[-1] == 'G01 X1.0000 Y1.0000 F45.0'
        assert all(move.endswith('F45.0') for move in back)
        # Cutting, the 0.05" either side of the corner is slow: 45 x 0.5 (shop) x 0.75 (a right angle)
        assert there == [
            'G01 X3.9500 Y1.0000 F45.0', 'G01 X4.0000 Y1.0000 F16.9',
            'G01 X4.0000 Y1.0500 F16.9', 'G01 X4.0000 Y2.0000 F45.0']

    def test_an_arc_is_cut_back_the_other_way(self):
        points = [dict(x=1, y=1), dict(x=3, y=1, line_type='arc', arc_center_x=2, arc_center_y=1,
                                       arc_direction='G02')]
        generator = WebGCodeGenerator(
            settings(line_lead_in_type='none', arc_slowdown_enabled=False), 'PathCutTest', DEPTH)
        lines = generator.generate_line_gcode([dict(points=points, compensation='none')], params())
        moves = cutting_moves(generator, lines)

        for start, end, centre in moves:
            if centre:
                assert centre == pytest.approx((2, 1))
        assert 'G03 X1.0000 Y1.0000 I-1.0000 J0.0000 F45.0' in generator.subroutines[1300]
        assert 'G02 X3.0000 Y1.0000 I1.0000 J0.0000 F45.0' in generator.subroutines[1300]

    def test_a_single_pass_does_not_go_back(self):
        generator, lines = cut(BENT, 'none', depth=0.05)

        assert generator.subroutines == {}
        ends = [xy(end) for _, end, _ in cutting_moves(generator, lines)]
        assert [end for end in ends if end in BENT] == BENT

    def test_hold_time_dwells_once_before_cutting(self):
        for subroutines in (True, False):
            generator, lines = cut(BENT, 'ramp', subroutines, hold_time=2)
            assert lines[2] == 'G04 P2000'
            assert sum('G04' in line for line in lines) == 1
            assert not any('G04' in sub for sub in generator.subroutines.values())


@EVERY_WAY
@EVERY_MACHINE
class TestClosedPaths:
    """A closed path ends where it starts, so there is nothing to go back along."""

    def test_every_pass_is_one_lap(self, lead_in, subroutines):
        generator, lines = cut(SQUARE, lead_in, subroutines)
        by_depth = flat_moves_by_depth(cutting_moves(generator, lines))

        assert len(by_depth) == PASSES
        for moves in by_depth.values():
            laps = [end for _, end in moves if end in SQUARE[1:]]
            assert laps == SQUARE[1:]

    def test_a_ramp_goes_back_out_to_its_lead_in_point_after_each_lap(self, lead_in, subroutines):
        generator, lines = cut(SQUARE, lead_in, subroutines)
        moves = cutting_moves(generator, lines)
        entry = xy(moves[0][0])
        descents = [start for start, end, _ in moves if end[2] < start[2] - 1e-9]

        assert len(descents) == PASSES
        assert all(xy(start) == pytest.approx(entry) for start in descents)
        assert xy(moves[-1][1]) == pytest.approx(entry)
