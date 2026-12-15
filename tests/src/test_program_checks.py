"""The one list of checks before a cut: src/utils/program_checks.py."""
import pytest

from src.constants import DIALECT_GRBLHAL, DIALECT_MACH3
from src.utils.gcode_reader import read_program
from src.utils.program_checks import CHECKS, ProgramLimits, check_program


def read(*lines, dialect=DIALECT_GRBLHAL, **more):
    return read_program('\n'.join(lines), dialect, **more)


def faults(*lines, limits=ProgramLimits(), **more):
    return [str(issue) for issue in check_program(read(*lines, **more), limits)]


ON = 'M03 S12000'


class TestTheList:

    def test_it_is_one_list_and_every_check_says_what_it_is_for(self):
        assert [check.name for check in CHECKS] == [
            'readable', 'arcs close', 'feeds set', 'spindle on', 'spindle speed', 'feed',
            'depth', 'rapids', 'z travel', 'on the table']
        assert all(check.purpose and callable(check.find) for check in CHECKS)

    def test_a_good_program_passes_every_check(self):
        assert faults('G20 G90', ON, 'G00 X1 Y0 Z0.2', 'G01 Z-0.1 F8', 'G02 I-1 J0 F30',
                      'G00 Z0.5', 'M05', 'M30') == []

    def test_faults_come_in_the_order_of_the_list(self):
        said = faults('G20 G90', 'M08', 'G01 X1', 'G03 X0 Y1.2 I-1 J0')
        assert [text.split(': ', 1)[1][:15] for text in said] == [
            'M08 is not a co', "This arc's cent", 'A cutting move ', 'A cut with the ']


class TestChecksThatNeedNoNumber:

    def test_what_could_not_be_read_is_a_fault(self):
        assert faults('G00 X1 (to the start)') == [
            'Line 1 (G00 X1 (TO THE START)): "(TO THE START)" cannot be read']

    def test_a_cut_with_no_feed(self):
        assert faults(ON, 'G01 X1', 'G01 X2') == [
            'Line 2 (G01 X1): A cutting move with no feed set, and on 1 more line']

    def test_a_cut_with_the_spindle_off(self):
        assert faults('G01 X1 F10') == ['Line 1 (G01 X1 F10): A cut with the spindle off']
        assert faults(ON, 'G01 X1 F10', 'M05', 'G00 X0') == []


class TestArcsClose:
    """An arc must end on its own circle: grblHAL's rule, held to for every controller."""

    def test_an_arc_whose_centre_is_nearer_one_end_than_the_other(self):
        # A radius of 1; the end is 0.01 off it: more than 0.1% and 0.005 mm
        said = faults(ON, 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F30')
        assert said == ["Line 3 (G03 X0 Y1.01 I-1 J0 F30): This arc's centre is not the same "
                        'distance from both its ends (out by 0.01"). Check the centre and the '
                        'two points']

    def test_out_by_no_more_than_rounding_passes(self):
        assert faults(ON, 'G00 X1 Y0', 'G03 X0 Y1.0001 I-1 J0 F30') == []

    def test_a_big_arc_may_be_out_by_a_thousandth_of_its_radius_and_no_more_than_half_a_millimetre(self):
        assert faults(ON, 'G00 X10 Y0', 'G03 X0 Y10.009 I-10 J0 F30') == []
        assert faults(ON, 'G00 X30 Y0', 'G03 X0 Y30.025 I-30 J0 F30')

    def test_it_is_a_fault_in_a_mach3_program_too(self):
        assert 'not the same distance from both its ends' in faults(
            ON, 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F30', dialect=DIALECT_MACH3)[0]

    def test_the_same_arc_on_every_pass_is_said_once(self):
        arc = 'G03 X0 Y1.01 I-1 J0 F30'
        assert len(faults(ON, 'G00 X1 Y0', arc, 'G00 X1 Y0', arc, 'G00 X1 Y0', arc)) == 1


class TestLimits:
    """The checks that hold a program to a number: what a controller would carry out
    without a word."""

    GOOD = ('G20 G90', 'G00 Z0.5', 'G00 X0 Y0', 'M03 S12000', 'G00 X1 Y1 Z0.2', 'G00 Z0.05',
            'G01 Z-0.26 F8', 'G01 X2 F40', 'G00 Z0.5', 'M05', 'M30')
    LIMITS = ProgramLimits(deepest_z=-0.35, rapid_floor=0.05, spindle_range=(6000, 24000),
                           max_feed=200, max_height=4)

    def faults(self, *lines, limits=LIMITS):
        return faults(*lines, limits=limits)

    def changed(self, old, new, limits=LIMITS):
        assert old in self.GOOD
        return self.faults(*[new if line == old else line for line in self.GOOD], limits=limits)

    def test_a_program_inside_every_limit_has_no_faults(self):
        assert self.faults(*self.GOOD) == []

    def test_no_limits_no_faults(self):
        assert self.changed('G01 Z-0.26 F8', 'G01 Z-9 F900', limits=ProgramLimits()) == []

    def test_too_deep(self):
        said = self.changed('G01 Z-0.26 F8', 'G01 Z-2.6 F8')
        assert len(said) == 1
        assert said[0].startswith('Line 7 (G01 Z-2.6 F8): This cut goes 2.6" deep. '
                                  'The most allowed is 0.35"')
        assert 'and on 1 more line' in said[0]  # The cut along the bottom

    def test_a_rapid_down_to_below_the_floor(self):
        said = self.changed('G00 Z0.05', 'G00 Z0')
        assert said == ['Line 6 (G00 Z0): A rapid at Z 0.0000: '
                        'rapids must stay at or above 0.0500']

    def test_a_rapid_sideways_under_the_floor(self):
        assert 'A rapid at Z -0.2600' in self.changed('G01 X2 F40', 'G00 X2')[0]

    def test_a_rapid_straight_up_out_of_a_hole_is_fine(self):
        assert self.faults('M03 S12000', 'G00 Z0.05', 'G01 Z-0.2 F8', 'G00 Z0', 'G01 Z-0.3',
                           'G00 Z0.5') == []

    def test_a_cut_with_the_spindle_off(self):
        said = self.changed('M03 S12000', 'G04 P1')
        assert said == ['Line 7 (G01 Z-0.26 F8): A cut with the spindle off, '
                        'and on 1 more line']

    @pytest.mark.parametrize('speed', [3000, 30000])
    def test_a_spindle_speed_outside_the_range(self, speed):
        said = self.changed('M03 S12000', f'M03 S{speed}')
        assert (f"The spindle speed is {speed} RPM. The machine runs from 6000 to 24000"
                in said[0])

    def test_a_feed_above_the_top_speed(self):
        assert "The feed is 400 inches a minute. The machine's top speed is 200" in self.changed(
            'G01 X2 F40', 'G01 X2 F400')[0]

    def test_taller_than_the_machine(self):
        said = self.changed('G00 Z0.5', 'G00 Z4.5')
        assert 'The tool rises and falls 4.76" in all. The machine\'s Z travel is 4"' in said[0]

    def test_where_the_stock_s_thickness_is_known_too_deep_says_it(self):
        limits = ProgramLimits(deepest_z=-0.35, stock_thickness=0.25)
        said = self.changed('G01 Z-0.26 F8', 'G01 Z-2.6 F8', limits=limits)
        assert ('This cut goes 2.6" deep. The stock is 0.25" thick, and 0.1" below it is the '
                'most allowed') in said[0]




class TestOnTheTable:
    """The table check: the whole program, placed at the work zero the machine has
    now, against the edges of the table. Only a homed machine knows either."""

    TABLE = {'x': (0.0, 22.0), 'y': (0.0, 32.0), 'z': (-5.5, 0.0)}

    def said(self, x=(0.0, 10.0), y=(0.0, 9.0), z=(-0.5, 0.5), zero=None, table=TABLE):
        """What is said of a program that reaches these work positions, with work
        zero at machine X5 Y5 Z-1 (or `zero`)."""
        limits = ProgramLimits(table=table, work_zero=zero or {'x': 5.0, 'y': 5.0, 'z': -1.0})
        program = (ON, f'G00 X{x[0]} Y{y[0]} Z{z[1]}', f'G01 Z{z[0]} F5',
                   f'G01 X{x[1]} Y{y[1]} F30')
        found = check_program(read(*program, start=(x[0], y[0], z[1])), limits)
        return [issue.message for issue in found]

    def test_a_program_that_stays_on_the_table_passes(self):
        assert self.said() == []
        assert self.said(x=(-5.0, 17.0), y=(-5.0, 27.0), z=(-4.5, 1.0)) == []

    @pytest.mark.parametrize('axis, reach, edge', [
        ('x', (0.0, 18.2), '1.20 inches past the right edge of the table'),
        ('x', (-6.0, 1.0), '1.00 inches past the left edge of the table'),
        ('y', (0.0, 30.0), '3.00 inches past the back edge of the table'),
        ('y', (-5.5, 1.0), '0.50 inches past the front edge of the table'),
        ('z', (-5.0, 0.5), '0.50 inches below the bottom of its travel'),
        ('z', (-0.5, 1.25), '0.25 inches above the top of its travel'),
    ])
    def test_off_the_table_names_the_edge_and_how_far(self, axis, reach, edge):
        assert self.said(**{axis: reach}) == [
            f'This cut would go {edge}. Move the stock or work zero']

    def test_the_edge_passed_by_the_most_is_the_one_named(self):
        assert 'past the back edge' in self.said(x=(0.0, 18.0), y=(0.0, 30.0))[0]

    def test_the_same_reach_fits_or_not_by_where_work_zero_is(self):
        assert self.said(zero={'x': 15.0, 'y': 5.0, 'z': -1.0}) != []
        assert self.said(zero={'x': 12.0, 'y': 5.0, 'z': -1.0}) == []

    def test_where_the_table_is_not_known_it_is_not_judged(self):
        assert self.said(x=(0.0, 99.0), table=None) == []
        assert self.said(x=(0.0, 99.0), y=(0.0, 99.0), table={'z': (-5.5, 0.0)}) == []


class TestWhereAFaultIs:
    """Told what wrote each line, a fault names it (ProgramIssue.source): once
    for each operation it is in. The sources are whatever the caller gives."""

    # Two cuts, each going too deep at a feed that is too fast, by a header and a footer
    LINES = ('G20 G90', 'M03 S12000',
             'G00 X1 Y1 Z0.2', 'G01 Z-0.5 F300', 'G01 X2 F300', 'G00 Z0.5',
             'G00 X5 Y1 Z0.2', 'G01 Z-0.6 F300', 'G01 X6 F300', 'G01 Z-0.7 F300', 'G00 Z0.5',
             'M05', 'M30')
    SOURCES = [None, None, 'first', 'first', 'first', 'first',
               'second', 'second', 'second', 'second', 'second', None, None]

    def issues(self, limits, lines=LINES, sources=SOURCES):
        return [(issue.source, str(issue))
                for issue in check_program(read(*lines, sources=sources), limits)]

    def test_a_fault_in_two_operations_is_said_for_each(self):
        assert self.issues(ProgramLimits(deepest_z=-0.35)) == [
            ('first', 'Line 4 (G01 Z-0.5 F300): This cut goes 0.5" deep. The most allowed is '
                      '0.35", and on 1 more line'),
            # At its deepest line, not its first
            ('second', 'Line 10 (G01 Z-0.7 F300): This cut goes 0.7" deep. The most allowed is '
                       '0.35", and on 2 more lines'),
        ]

    def test_told_nothing_it_is_said_once_as_it_always_was(self):
        assert self.issues(ProgramLimits(deepest_z=-0.35), sources=()) == [
            (None, 'Line 10 (G01 Z-0.7 F300): This cut goes 0.7" deep. The most allowed is '
                   '0.35", and on 4 more lines')]

    def test_a_fault_that_is_not_about_one_operation_names_none(self):
        """The feed and the spindle speed are the material's and the tool's."""
        limits = ProgramLimits(max_feed=200, spindle_range=(15000, 24000))
        assert self.issues(limits) == [
            (None, 'Line 4 (G01 Z-0.5 F300): The spindle speed is 12000 RPM. The machine '
                   'runs from 15000 to 24000, and on 4 more lines'),
            (None, "Line 4 (G01 Z-0.5 F300): The feed is 300 inches a minute. The machine's "
                   'top speed is 200, and on 4 more lines'),
        ]

    def test_the_same_bad_arc_in_two_operations_is_said_for_each(self):
        lines = ('M03 S12000', 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F30',
                 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F30', 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F30')
        said = self.issues(ProgramLimits(), lines, [None, 'a', 'a', 'a', 'a', 'b', 'b'])
        assert [(source, text[:6]) for source, text in said] == [('a', 'Line 3'), ('b', 'Line 7')]

    def test_what_cannot_be_read_names_what_wrote_it(self):
        assert self.issues(ProgramLimits(), ('G00 X1', 'M08'), [None, 'coolant']) == [
            ('coolant', 'Line 2 (M08): M08 is not a code this controller is known to take')]

    def test_a_move_in_a_subroutine_has_the_source_of_its_call(self):
        from src.utils.subroutine_generator import generate_subroutine_file
        path = read('G90', r'M98 (-C:\Mach3\GCode\Job\1300.nc) L2',
                    dialect=DIALECT_MACH3, sources=[None, 'row'],
                    subroutines={1300: generate_subroutine_file(['G91', 'G01 X1 F10', 'G90'])})
        assert [move.source for move in path.moves] == ['row', 'row']


class TestWhatAFaultIsAbout:
    """Each fault has the name of its check and what kind of thing it is about,
    so the site can say where to put it right. The message itself never does:
    the agent says it too."""

    def test_every_check_says_what_it_is_about(self):
        assert {check.name: check.about for check in CHECKS} == {
            'readable': 'program', 'arcs close': 'operation', 'feeds set': 'program',
            'spindle on': 'program', 'spindle speed': 'parameters', 'feed': 'parameters',
            'depth': 'operation', 'rapids': 'program', 'z travel': 'settings',
            'on the table': 'machine'}

    def test_a_fault_carries_its_check_and_what_it_is_about(self):
        issues = check_program(
            read(ON, 'G00 X1 Y0', 'G03 X0 Y1.01 I-1 J0 F300'), ProgramLimits(max_feed=200))
        assert [(issue.check, issue.about, issue.place) for issue in issues] == [
            ('arcs close', 'operation', (0.0, 1.01)), ('feed', 'parameters', None)]

    def test_no_message_says_where_on_the_site_to_go(self):
        issues = check_program(
            read('M08', 'M03 S100', 'G00 Z9', 'G00 X1 Y0 Z-1', 'G03 X0 Y1.2 Z-5 I-1 J0 F900'),
            ProgramLimits(deepest_z=-0.3, stock_thickness=0.2, rapid_floor=0.0,
                          spindle_range=(6000, 24000), max_feed=200, max_height=4))
        assert len(issues) == 7
        assert not any('Settings' in issue.message for issue in issues)
