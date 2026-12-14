"""Tests for src/utils/gcode_reader.py, and for the two dialects the engine writes."""
import math

import pytest

from src.constants import DIALECT_GRBLHAL, DIALECT_MACH3, dialect_for_controller
from src.gcode_generator import GenerationSettings, ToolParams, WebGCodeGenerator
from src.pattern_expander import expand_all_operations
from src.utils.gcode_format import dwell_seconds, generate_hold_dwell, generate_warmup_dwell
from src.utils.gcode_reader import ARC, DWELL, FEED, RAPID, compare_paths, read_program
from src.utils.program_checks import ProgramLimits, check_program
from src.utils.subroutine_generator import generate_subroutine_file, subroutine_body


def read(*lines, dialect=DIALECT_GRBLHAL, **more):
    return read_program('\n'.join(lines), dialect, **more)


def ends(path):
    return [move.end for move in path.moves]


class TestFollowingAProgram:

    def test_absolute_and_relative_moves(self):
        path = read('G20 G90', 'G00 X1 Y2 Z0.5', 'G91', 'G01 X0.5 Z-0.6 F10', 'G90', 'G01 X0 F20')

        assert [move.kind for move in path.moves] == [RAPID, FEED, FEED]
        assert ends(path) == [(1, 2, 0.5), (1.5, 2, pytest.approx(-0.1)), (0, 2, pytest.approx(-0.1))]
        assert [move.feed for move in path.moves] == [None, 10, 20]
        assert [move.line for move in path.moves] == [2, 4, 6]
        assert path.issues == []

    def test_the_kind_of_move_and_the_feed_carry_on_to_the_next_line(self):
        path = read('G01 X1 F12', 'Y1', 'X0')
        assert [(move.kind, move.feed) for move in path.moves] == [(FEED, 12)] * 3

    def test_an_arc_is_centred_by_i_and_j_from_where_it_starts(self):
        path = read('G00 X1 Y0', 'G03 X0 Y1 I-1 J0 F30')
        arc = path.moves[1]

        assert arc.kind == ARC and not arc.clockwise
        assert arc.centre == (0, 0)
        assert arc.sweep == pytest.approx(math.pi / 2)
        assert arc.length == pytest.approx(math.pi / 2)
        assert arc.point_at(0.5) == pytest.approx((math.sqrt(0.5), math.sqrt(0.5), 0))

    def test_the_same_ends_the_other_way_round_is_the_long_way(self):
        arc = read('G00 X1 Y0', 'G02 X0 Y1 I-1 J0 F30').moves[1]
        assert arc.clockwise
        assert arc.sweep == pytest.approx(3 * math.pi / 2)

    @pytest.mark.parametrize('lap', ['G02 I-0.5 J0 F30', 'G91\nG02 X0 Y0 Z-0.1 I-0.5 J0 F30'])
    def test_an_arc_that_ends_where_it_starts_is_a_full_circle(self, lap):
        arc = read('G00 X2 Y1', lap).moves[1]

        assert arc.sweep == pytest.approx(2 * math.pi)
        assert arc.point_at(0.5)[:2] == pytest.approx((1, 1))
        assert arc.end[:2] == (2, 1)

    def test_an_arc_going_down_is_longer_than_it_is_round(self):
        arc = read('G00 X1 Y0', 'G91', 'G02 X0 Y0 Z-1 I-1 J0 F30').moves[1]
        assert arc.length == pytest.approx(math.hypot(2 * math.pi, 1))
        assert arc.point_at(0.25) == pytest.approx((0, -1, -0.25))

    def test_an_arc_as_points_stays_within_the_error_asked_for(self):
        arc = read('G00 X1 Y0', 'G02 I-1 J0 F30').moves[1]
        points = arc.points(chord_error=0.001)

        assert points[0] == arc.start and points[-1] == arc.end
        for a, b in zip(points, points[1:]):
            middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            assert 1 - math.hypot(*middle) <= 0.001 + 1e-9

    def test_millimetres_are_read_as_inches(self):
        path = read('G21', 'G01 X25.4 F254')
        assert path.moves[0].end == pytest.approx((1, 0, 0))
        assert path.moves[0].feed == pytest.approx(10)

    def test_the_spindle_speed_is_kept_with_each_move(self):
        path = read('G00 X1', 'M03 S12000', 'G01 X2 F10', 'M05', 'G00 X0')
        assert [move.spindle for move in path.moves] == [0, 12000, 0]

    def test_nothing_after_the_end_of_the_program_is_read(self):
        assert len(read('G00 X1', 'M30', 'G00 X2').moves) == 1

    def test_it_can_start_from_anywhere(self):
        path = read('G91', 'G00 X1', start=(3, 4, 5))
        assert path.moves[0].start == (3, 4, 5)
        assert path.end == (4, 4, 5)


class TestSubroutines:

    SUBROUTINE = generate_subroutine_file(['G91', 'G01 X1 F10', 'G90'])

    def test_a_mach3_call_is_followed_as_many_times_as_it_says(self):
        path = read('G00 X0 Y0', 'M98 (-C:\\Mach3\\GCode\\Part_Job\\1300.nc) L3', 'G00 Y1',
                    dialect=DIALECT_MACH3, subroutines={1300: self.SUBROUTINE})

        assert ends(path) == [(0, 0, 0), (1, 0, 0), (2, 0, 0), (3, 0, 0), (3, 1, 0)]
        assert [move.line for move in path.moves] == [1, 2, 2, 2, 3]
        assert path.issues == []

    def test_a_call_of_a_file_that_is_not_there_is_an_issue(self):
        path = read('M98 (-C:\\Mach3\\GCode\\Part_Job\\1300.nc) L3', dialect=DIALECT_MACH3)
        assert 'no subroutine 1300' in str(path.issues[0])

    def test_grblhal_has_no_calls(self):
        path = read('M98 (-C:\\Mach3\\GCode\\Part_Job\\1300.nc) L3')
        assert path.moves == []
        assert path.issues

    def test_the_body_of_a_subroutine_is_its_file_without_the_ending(self):
        assert subroutine_body(self.SUBROUTINE) == ['G91', 'G01 X1 F10', 'G90']


class TestDwells:

    def test_the_two_kinds_are_written_apart(self):
        assert generate_warmup_dwell(2) == 'G04 P2'
        assert generate_hold_dwell(0.5, DIALECT_MACH3) == 'G04 P500'
        assert generate_hold_dwell(0.5, DIALECT_GRBLHAL) == 'G04 P0.500'

    def test_and_read_back_as_the_seconds_meant(self):
        assert dwell_seconds(2, DIALECT_MACH3, is_warmup=True) == 2
        assert dwell_seconds(500, DIALECT_MACH3, is_warmup=False) == 0.5
        assert dwell_seconds(0.5, DIALECT_GRBLHAL, is_warmup=False) == 0.5

    def test_the_wait_after_the_spindle_starts_is_the_warm_up(self):
        mach3 = read('M03 S10000', 'G04 P2', 'G00 X1', 'G04 P500', dialect=DIALECT_MACH3)
        grblhal = read('M03 S10000', 'G04 P2', 'G00 X1', 'G04 P0.500')

        assert [move.dwell for move in mach3.moves if move.kind == DWELL] == [2, 0.5]
        assert compare_paths(mach3, grblhal) == []


class TestIssues:
    """What the reader could not read, or a code the controller is not known to take.
    Everything else that can be wrong with a program is in test_program_checks.py."""

    @pytest.mark.parametrize('line, said', [
        ('G83 X1 Y1 Z-0.5 R0.1 Q0.05 F5', 'G83 is not a code'),
        ('M08', 'M08 is not a code'),
        ('G01 X1 A90 F10', 'The word A'),
        ('N10 G00 X1', 'The word N'),
        ('G00 X1 (to the start)', 'cannot be read'),
        ('G02 X1 Y1 F10', 'no I or J'),
        ('G04', 'no P word'),
        ('X1 Y1', 'before any of G0'),
    ])
    def test_what_a_grblhal_board_is_not_known_to_take(self, line, said):
        issues = read('G20 G90', line).issues
        assert issues and said in str(issues[0])
        assert issues[0].line == 2

    def test_each_move_keeps_the_line_it_was_written_as(self):
        assert [move.text for move in read('G00 X1', 'g01 x2 f10').moves] == ['G00 X1', 'G01 X2 F10']


class TestTimeAndExtent:

    def test_time_is_distance_over_feed_and_the_waits(self):
        path = read('G00 X2', 'G01 X3 F30', 'G04 P1.5')
        # 2 inches at the rapid rate given, 1 inch at 30 a minute, 1.5 seconds
        assert path.seconds(rapid_rate=120) == pytest.approx(1 + 2 + 1.5)

    def test_extent_takes_in_the_bulge_of_an_arc(self):
        path = read('G00 X1 Y0 Z0.5', 'G01 Z-0.25 F5', 'G02 X-1 Y0 I-1 J0 F30')
        lowest, highest = path.extent()
        assert lowest == pytest.approx((-1, -1, -0.25), abs=1e-3)
        assert highest == pytest.approx((1, 0, 0.5), abs=1e-3)

    def test_a_program_with_no_moves_has_no_extent(self):
        assert read('G20 G90').extent() is None


class TestComparingPaths:

    def test_each_difference_is_a_sentence(self):
        expected = read('G00 X1', 'G01 X2 F10', 'G04 P1')
        assert compare_paths(expected, read('G00 X1', 'G01 X2 F10', 'G04 P1')) == []
        assert 'feed is 12.0, expected 10.0' in compare_paths(
            expected, read('G00 X1', 'G01 X2 F12', 'G04 P1'))[0]
        assert 'end is' in compare_paths(expected, read('G00 X1', 'G01 X2.001 F10', 'G04 P1'))[0]
        assert 'a feed was expected, not a rapid' in compare_paths(
            expected, read('G00 X1', 'G00 X2', 'G04 P1'))[0]
        assert '3 moves were expected and there are 2' in compare_paths(
            expected, read('G00 X1', 'G01 X2 F10'))[0]

    def test_an_arc_the_other_way_is_a_difference(self):
        assert 'turns the other way' in ' '.join(compare_paths(
            read('G00 X1', 'G02 I-1 J0 F10'), read('G00 X1', 'G03 I-1 J0 F10')))


class TestDialects:

    def test_each_controller_has_a_dialect(self):
        assert dialect_for_controller('mach3') == DIALECT_MACH3
        assert dialect_for_controller('grblhal') == DIALECT_GRBLHAL
        assert dialect_for_controller('grbl') == DIALECT_GRBLHAL
        assert dialect_for_controller(None) == DIALECT_MACH3
        assert dialect_for_controller('something new') == DIALECT_MACH3

    @staticmethod
    def generate(dialect, supports_subroutines=True, **more):
        settings = GenerationSettings(
            safety_height=0.5, travel_height=0.2, spindle_warmup_seconds=2,
            supports_subroutines=supports_subroutines, supports_canned_cycles=True,
            gcode_base_path='C:\\Mach3\\GCode', max_x=25.0, max_y=32.0, dialect=dialect, **more)
        operations = {'drill_holes': [
            {'type': 'pattern_linear', 'start_x': 1, 'start_y': 1, 'axis': 'x', 'spacing': 0.5,
             'count': 4}]}
        return WebGCodeGenerator(settings, 'Row', 0.25).generate(
            expand_all_operations(operations),
            drill_params=ToolParams(spindle_speed=3000, feed_rate=6.0, plunge_rate=3.0,
                                    pecking_depth=0.1),
            original_operations=operations)

    def test_grblhal_gets_the_mach3_program_with_its_loops_written_out(self):
        mach3 = self.generate(DIALECT_MACH3)
        grblhal = self.generate(DIALECT_GRBLHAL)
        call = next(line for line in mach3.main_gcode.split('\n') if line.startswith('M98'))
        body = '\n'.join(subroutine_body(mach3.subroutines[1000]))

        assert call.endswith('L3')
        assert grblhal.subroutines == {}
        assert grblhal.main_gcode == mach3.main_gcode.replace(call, '\n'.join([body] * 3))

    def test_grblhal_is_written_the_same_whatever_the_subroutine_setting(self):
        """It is the trusted Mach3 path, not the engine's other way of drilling a row."""
        assert (self.generate(DIALECT_GRBLHAL, supports_subroutines=False).main_gcode
                == self.generate(DIALECT_GRBLHAL).main_gcode)

    def test_the_result_names_its_dialect(self):
        assert self.generate(DIALECT_MACH3).dialect == DIALECT_MACH3
        assert self.generate(DIALECT_GRBLHAL).dialect == DIALECT_GRBLHAL


class TestRapidClearance:
    """Rapids kept above the surface: GenerationSettings.rapid_clearance."""

    generate = staticmethod(TestDialects.generate)

    def test_with_none_the_program_is_as_it_always_was(self):
        assert (self.generate(DIALECT_MACH3, rapid_clearance=0.0).main_gcode
                == self.generate(DIALECT_MACH3).main_gcode)
        assert self.generate(DIALECT_MACH3).main_gcode.split('\n')[1] == 'G00 X0 Y0 Z0'

    @pytest.mark.parametrize('dialect', [DIALECT_MACH3, DIALECT_GRBLHAL])
    def test_no_rapid_goes_nearer_the_surface_and_the_tool_is_fed_the_rest(self, dialect):
        result = self.generate(dialect, rapid_clearance=0.05)
        path = read_program(result.main_gcode, dialect, result.subroutines)

        assert result.main_gcode.split('\n')[1:3] == ['G00 Z0.5000', 'G00 X0 Y0']
        assert check_program(path, ProgramLimits(rapid_floor=0.05)) == []
        assert check_program(path, ProgramLimits(rapid_floor=0.06)) != []
        # Each time the tool comes down to the surface: a rapid to the clearance, then
        # fed the rest at the plunge rate. Once for each of the three holes in the loop,
        # and once for each of the last hole's three pecks
        fed = [move for move in path.moves
               if move.kind == FEED and move.start[2] == 0.05 and move.end[2] == 0]
        assert len(fed) == 6 and {move.feed for move in fed} == {3.0}

    def test_both_dialects_still_trace_the_same_path(self):
        mach3 = self.generate(DIALECT_MACH3, rapid_clearance=0.05)
        grblhal = self.generate(DIALECT_GRBLHAL, rapid_clearance=0.05)
        assert compare_paths(
            read_program(mach3.main_gcode, DIALECT_MACH3, mach3.subroutines),
            read_program(grblhal.main_gcode, DIALECT_GRBLHAL)) == []

    def test_the_holes_are_as_deep_with_a_clearance_as_without(self):
        def deepest(result):
            return read_program(result.main_gcode, DIALECT_GRBLHAL).extent()[0][2]
        assert deepest(self.generate(DIALECT_GRBLHAL, rapid_clearance=0.05)) == pytest.approx(
            deepest(self.generate(DIALECT_GRBLHAL)))
