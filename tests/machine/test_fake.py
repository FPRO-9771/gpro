"""The fake machine's own behaviour: what the contract tests do not pin down."""
import time

import pytest

from machine.contract import ProblemKind, ProgramOutcome, RefusedError, State
from machine.fake import LINES_AHEAD, FakeMachine, ManualClock, RealClock
from machine.rig import Situation
from tests.machine.helpers import program


@pytest.fixture
def fake():
    return FakeMachine(Situation(work_zero_set=True), clock=ManualClock())


def run(fake: FakeMachine, gcode: str, seconds: float = 120):
    fake.run_program(program(gcode))
    fake.advance(seconds)
    return fake.status()


def test_it_takes_lines_in_ahead_of_the_tool(fake):
    """A bad line is refused while an earlier one is still being carried out."""
    bad = LINES_AHEAD - 2
    lines = ['M3 S10000 G1 X1 F6'] + ['G1 X2'] * 30
    fake.fail_program_at(bad)
    fake.run_program(program('\n'.join(lines)))
    fake.advance(0.2)
    status = fake.status()
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR and status.problem.line == bad
    assert status.program.line_reached < bad


def test_a_line_far_ahead_is_not_seen_until_the_tool_gets_near(fake):
    lines = ['M3 S10000 G1 X1 F60'] * 2 + ['G1 X0', 'G1 X1'] * 20
    fake.fail_program_at(40)
    fake.run_program(program('\n'.join(lines)))
    fake.advance(0.5)
    assert fake.status().state == State.RUNNING
    fake.advance(120)
    assert fake.status().problem.line == 40


def test_a_straight_cut_ends_where_it_says(fake):
    status = run(fake, 'G20 G90 M3 S10000\nG1 X1 Y2 Z-0.5 F120')
    assert (status.position['x'], status.position['y'], status.position['z']) == (1, 2, -0.5)


def test_millimetres_and_relative_moves(fake):
    status = run(fake, 'G21 G91 M3 S10000\nG1 X25.4 F600\nG1 X25.4')
    assert status.position['x'] == pytest.approx(2.0)


def test_an_arc_goes_round_its_centre(fake):
    """A half circle from (0,0) to (2,0) about (1,0): clockwise passes y=+1."""
    fake.run_program(program('G20 G90 M3 S10000\nG2 X2 Y0 I1 J0 F60'))
    highest = 0.0
    while fake.status().state == State.RUNNING:
        fake.advance(0.05)
        highest = max(highest, fake.status().position['y'])
    assert highest == pytest.approx(1.0, abs=0.01)
    assert fake.status().position['x'] == pytest.approx(2.0)


def test_a_full_circle_comes_back(fake):
    fake.run_program(program('G20 G90 M3 S10000\nG3 X0 Y0 I0.5 J0 F60'))
    fake.advance(1)
    assert fake.status().position['x'] > 0.1, 'it is going round, not standing still'
    fake.advance(60)
    status = fake.status()
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert status.position['x'] == pytest.approx(0) and status.position['y'] == pytest.approx(0)


def test_an_arc_with_no_axis_word_is_a_full_circle(fake):
    """As GPRO writes the flat lap of a circle, and as grblHAL's firmware cut it."""
    fake.run_program(program('G20 G90 M3 S10000\nG0 X1 Y0\nG2 I-0.5 J0 F60'))
    lowest = 0.0
    while fake.status().state == State.RUNNING:
        fake.advance(0.05)
        lowest = min(lowest, fake.status().position['x'])
    status = fake.status()
    assert lowest == pytest.approx(0.0, abs=0.01), 'it went round to the far side'
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert status.position['x'] == pytest.approx(1) and status.position['y'] == pytest.approx(0)


def check(fake: FakeMachine, gcode: str):
    """The pretend controller reads a program, as a board does in check mode. The
    checks before a cut are not made for a check, so what it refuses is seen."""
    fake.check_program(program(gcode))
    fake.advance(60)
    return fake.status()


def test_an_arc_whose_end_is_off_its_circle_is_refused(fake):
    status = check(fake, 'G20 G90\nG2 X2 Y0.1 I1 J0 F60')
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR and status.problem.line == 2


def test_a_cut_with_no_feed_is_refused(fake):
    assert check(fake, 'G1 X1').problem.kind == ProblemKind.PROGRAM_ERROR


def test_a_faulty_program_never_reaches_the_pretend_controller_to_be_run(fake):
    with pytest.raises(RefusedError, match='no feed set'):
        fake.run_program(program('M3 S10000 G1 X1'))


def test_a_dwell_is_in_seconds(fake):
    fake.run_program(program('G4 P2'))
    fake.advance(1.5)
    assert fake.status().state == State.RUNNING
    fake.advance(1)
    assert fake.status().program.outcome == ProgramOutcome.FINISHED


def test_comments_blank_lines_and_line_numbers_are_passed_over(fake):
    status = run(fake, '%\n(a comment)\n\nN10 G1 X1 F60 ; to the right\nM30\nG1 X9')
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert status.position['x'] == 1, 'nothing after the end of the program is read'
    assert status.program.total_lines == 6


def test_a_machine_not_homed_runs_onto_its_switch_and_alarms():
    """Without homing nothing guards the edge of the table but the switches."""
    fake = FakeMachine(clock=ManualClock())
    fake.jog('x', -30, 30)
    fake.advance(60)
    status = fake.status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.LIMIT
    assert status.input_named('X/Z limit').active
    fake.unlock()
    fake.jog('x', 1, 30)
    fake.advance(5)
    status = fake.status()
    assert status.state == State.READY
    assert not status.input_named('X/Z limit').active


def test_the_axis_with_no_switch_cannot_be_homed():
    fake = FakeMachine(clock=ManualClock())
    fake.home('a')
    status = fake.status()
    assert status.state == State.READY and status.problem.kind == ProblemKind.REFUSED


def test_homing_one_axis_at_a_time_ends_homed_when_all_are_done():
    fake = FakeMachine(clock=ManualClock())
    for axis in ('z', 'x', 'y'):
        assert not fake.status().homed
        fake.home(axis)
        fake.advance(60)
    status = fake.status()
    assert status.homed and status.position_trusted
    assert status.machine_position == {'x': 0, 'y': 0, 'z': 0, 'a': 0}


def test_a_raw_line_can_change_a_setting_so_it_differs_from_known_good():
    fake = FakeMachine(clock=ManualClock())
    fake.send_raw('steps_x=9000')
    changed = {s.id: s for s in fake.read_settings()}
    assert changed['steps_x'].value == '9000' and changed['steps_x'].differs
    assert any('send_raw' in line for line in fake.board_log())


def test_with_a_real_clock_listeners_are_told_without_being_asked():
    fake = FakeMachine(clock=RealClock(speed=20)).start()
    heard = []
    fake.subscribe(heard.append)
    try:
        fake.jog('x', 1, 30)
        deadline = time.monotonic() + 5
        while (not heard or heard[-1].state != State.READY) and time.monotonic() < deadline:
            time.sleep(0.02)
    finally:
        fake.close()
    assert heard[0].state == State.MOVING
    assert heard[-1].state == State.READY
    assert heard[-1].position['x'] == pytest.approx(6.0)
