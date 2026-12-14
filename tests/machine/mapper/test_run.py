"""Sending a program: what the firmware on a desk showed has to be handled.

See ``plans/machine-control/03-mapper.md``, "Sending a program".
"""
import pytest

from machine.contract import OverrideKind, ProblemKind, ProgramOutcome, State
from machine.grbl import protocol
from machine.mapper.run import numbered, override_bytes
from tests.machine.helpers import LONG, SQUARE, program
from tests.machine.mapper.conftest import settle, until

# More moves than the board takes in at once (100)
MANY = program('\n'.join(['G20 G90', 'M3 S10000']
                         + [f'G1 X{0.1 + 0.1 * (i % 2):g} F6' for i in range(160)]
                         + ['M5', 'M30']), name='many')


# --- Lines as they are sent ---

@pytest.mark.parametrize('text, sent', [
    ('G1 X1 F30', 'N7 G1 X1 F30'),
    ('  G0 Z0.2  ', 'N7 G0 Z0.2'),
    ('N120 G1 X1', 'N7 G1 X1'),
    ('n5G1 X1', 'N7 G1 X1'),
    ('(a comment)', 'N7 (a comment)'),
    ('', None), ('   ', None), ('%', None),
])
def test_every_line_is_sent_with_its_own_line_number(text, sent):
    assert numbered(text, 7) == sent


@pytest.mark.parametrize('now, wanted, names', [
    (100, 100, ['reset']),
    (60, 100, ['reset']),
    (100, 50, ['-10'] * 5),
    (100, 137, ['+10'] * 3 + ['+1'] * 7),
    (50, 45, ['-1'] * 5),
    (50, 120, ['+10'] * 7),
])
def test_an_override_is_reached_in_steps_of_ten_and_one(now, wanted, names):
    table = protocol.FEED_OVERRIDE
    assert override_bytes(table, now, wanted) == [table[name] for name in names]


# --- On the simulated board ---

def test_lines_go_to_the_board_numbered_and_blank_ones_are_not_sent(machine):
    machine.run_program(program('G20 G90\n\nM3 S10000\nG1 X0.2 F120\n%\nM5'))
    assert settle(machine).program.outcome == ProgramOutcome.FINISHED
    sent = [line for line in machine.sim.lines if line.startswith('N')]
    assert sent == ['N1 G20 G90', 'N3 M3 S10000', 'N4 G1 X0.2 F120', 'N6 M5']
    assert machine.status().program.total_lines == 6


def test_the_line_reached_lags_the_line_sent(machine):
    def sent() -> int:
        return sum(1 for line in machine.sim.lines if line.startswith('N'))

    machine.run_program(MANY)
    status = until(machine, lambda s: sent() >= 100 and s.program.line_reached >= 3)
    assert status.program.line_reached < 30, 'a hundred moves were taken in ahead of the tool'
    machine.advance(1)
    assert sent() < len(MANY.gcode.splitlines()), 'and then the board made us wait'
    assert not status.program.line_approximate
    machine.stop()


def test_a_dwell_that_reports_idle_does_not_end_the_program(machine):
    machine.run_program(program('G20 G90 M3 S10000\nG1 X0.2 F120\nG4 P2\nG1 X0 F120'))
    seen = []
    machine.subscribe(seen.append)
    status = settle(machine)
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert status.position['x'] == pytest.approx(0, abs=0.001), 'the move after the dwell ran'
    finished = [s for s in seen if s.program.outcome == ProgramOutcome.FINISHED]
    assert all(s.program.line_reached == 4 for s in finished)


def test_finished_waits_for_the_motion_to_end(machine):
    seen = []
    machine.subscribe(seen.append)
    machine.run_program(SQUARE)
    settle(machine)
    still_running = [s for s in seen if s.state == State.RUNNING]
    assert still_running[-1].position['z'] == pytest.approx(0.2, abs=0.02)


def test_after_a_refused_line_the_board_is_stopped_cleared_and_the_spindle_off(machine):
    machine.rig = machine
    machine.fail_program_at(4)
    machine.run_program(program('G20 G90\nM3 S10000\nG1 X5 F30\nG1 X6\nG1 X7\nM5'))
    status = settle(machine)
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR
    assert status.problem.line == 4 and status.problem.line_text == 'G1 X6'
    assert 'error:20' in status.problem.raw
    assert not status.spindle.on
    assert status.position['x'] < 5, 'the move taken in before the bad line was stopped'
    assert 'N5 G1 X7' not in machine.sim.lines, 'nothing was sent after the refused line'
    assert machine.sim.lines[-1] == '' or '' in machine.sim.lines, 'the empty line that clears it'
    # The board takes G-code again
    machine.spindle_on(10000)
    assert machine.status().spindle.on and machine.status().problem is None


def test_stop_sends_nothing_more_of_the_program(machine):
    machine.run_program(MANY)
    until(machine, lambda s: s.program.line_reached >= 3)
    machine.stop()
    sent = len(machine.sim.lines)
    status = machine.status()
    assert status.state == State.READY
    assert status.program.outcome == ProgramOutcome.STOPPED
    assert not status.spindle.on
    machine.advance(1)
    assert [line for line in machine.sim.lines[sent:] if line.startswith('N')] == []
    assert machine.status().position == status.position


def test_a_pause_holds_back_the_lines_of_a_check(machine):
    machine.check_program(MANY)
    machine.pause()
    paused = until(machine, lambda s: s.state == State.PAUSED)
    machine.advance(0.5)
    assert machine.status().program.line_reached <= paused.program.line_reached + 1
    machine.resume()
    assert settle(machine).program.outcome == ProgramOutcome.FINISHED


def test_a_check_leaves_work_zero_and_the_board_out_of_check_mode(machine):
    machine.jog('x', 0.5, 30)
    settle(machine)
    before = machine.status()
    machine.check_program(SQUARE)
    status = settle(machine)
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert status.position == before.position
    assert all(status.work_zero_set[name] for name in 'xyz')
    assert machine.sim.state == 'Idle'
    assert machine.sim.lines.count('$C') == 2


def test_stop_during_a_check_leaves_check_mode(machine):
    machine.check_program(MANY)
    machine.pause()
    until(machine, lambda s: s.state == State.PAUSED)
    machine.stop()
    status = machine.status()
    assert status.state == State.READY
    assert status.program.outcome == ProgramOutcome.STOPPED
    assert machine.sim.state == 'Idle'


def test_the_line_reached_of_a_second_program_starts_again(machine):
    machine.run_program(SQUARE)
    settle(machine)
    seen = []
    machine.subscribe(seen.append)
    machine.run_program(LONG)
    until(machine, lambda s: s.program.line_reached >= 3)
    machine.stop()
    lines = [s.program.line_reached for s in seen if s.program.name == 'long']
    assert lines == sorted(lines) and lines[0] == 0


def test_a_feed_override_is_sent_as_steps_and_shown_at_once(machine):
    machine.run_program(LONG)
    until(machine, lambda s: s.program.line_reached >= 3)
    machine.set_override(OverrideKind.FEED, 70)
    assert machine.status().overrides.feed == 70
    assert machine.sim._feed_override == 70
    machine.set_override(OverrideKind.SPINDLE, 110)
    assert machine.sim._spindle_override == 110
    machine.stop()
