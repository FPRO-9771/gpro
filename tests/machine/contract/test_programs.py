"""Stories of a program, from its start to each way it can end.

See ``plans/machine-control/contract.md``, "Running a program".
"""
import pytest

from machine.contract import Activity, ProblemKind, ProgramOutcome, RefusedError, State
from tests.machine.helpers import LONG, SQUARE, program


def test_a_program_runs_to_the_end(zeroed):
    zeroed.machine.run_program(SQUARE)
    status = zeroed.machine.status()
    assert (status.state, status.activity) == (State.RUNNING, Activity.RUNNING)
    assert status.program.outcome == ProgramOutcome.RUNNING
    assert status.program.name == 'square'
    assert status.program.total_lines == 11
    assert not status.program.is_check

    cutting = zeroed.until(lambda s: s.position['z'] < 0)
    assert cutting.spindle.on and cutting.spindle.rpm == 10000
    assert 0 < cutting.program.line_reached <= 11

    status = zeroed.settle()
    assert status.state == State.READY
    assert status.problem is None
    assert status.program.outcome == ProgramOutcome.FINISHED
    assert not status.spindle.on
    assert status.position['x'] == pytest.approx(0.5, abs=0.001)
    assert status.position['z'] == pytest.approx(0.2, abs=0.001)


def test_the_line_reached_only_goes_forward_and_finished_means_motion_ended(zeroed):
    seen = []
    zeroed.machine.subscribe(seen.append)
    zeroed.machine.run_program(SQUARE)
    zeroed.settle()
    lines = [s.program.line_reached for s in seen]
    assert lines == sorted(lines)
    finished = [s for s in seen if s.program.outcome == ProgramOutcome.FINISHED]
    assert finished and all(s.state == State.READY for s in finished)
    assert finished[0].position == seen[-1].position, 'nothing moved after "finished"'


def test_the_last_program_is_kept_until_the_next_starts(zeroed):
    zeroed.machine.run_program(SQUARE)
    zeroed.settle()
    zeroed.machine.jog('x', 0.1, 30)
    assert zeroed.settle().program.outcome == ProgramOutcome.FINISHED
    zeroed.machine.check_program(LONG)
    assert zeroed.machine.status().program.name == 'long'


def test_a_bad_line_fails_the_program_with_the_spindle_off_and_nothing_moving(zeroed):
    zeroed.rig.fail_program_at(3)
    zeroed.machine.run_program(program('M3 S10000\nG1 X1 F30\nG1 X2\nG1 X3\nM5'))
    status = zeroed.settle()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR
    assert status.problem.line == 3
    assert '3' in status.problem.sentence
    assert status.program.outcome == ProgramOutcome.FAILED
    assert not status.spindle.on
    assert zeroed.after(1).position == status.position
    assert status.position['x'] < 2


def test_a_check_finds_a_bad_line_without_moving(zeroed):
    before = zeroed.machine.status().position
    zeroed.rig.fail_program_at(2)
    zeroed.machine.check_program(SQUARE)
    status = zeroed.settle()
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR
    assert status.problem.line == 2
    assert status.program.outcome == ProgramOutcome.FAILED
    assert status.position == before


def test_stop_while_running(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.until(lambda s: s.spindle.on and s.program.line_reached >= 3)
    zeroed.machine.stop()
    status = zeroed.machine.status()
    assert status.state in (State.READY, State.ALARM)
    assert status.program.outcome == ProgramOutcome.STOPPED
    assert not status.spindle.on
    assert isinstance(status.position_trusted, bool)
    assert zeroed.after(1).position == status.position


def test_stop_while_paused_ends_the_program(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(1)
    zeroed.machine.pause()
    zeroed.until(lambda s: s.state == State.PAUSED)
    zeroed.machine.stop()
    status = zeroed.machine.status()
    assert status.state in (State.READY, State.ALARM)
    assert status.program.outcome == ProgramOutcome.STOPPED


def test_estop_while_running_fails_the_program(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(1)
    zeroed.rig.press('E-stop')
    status = zeroed.machine.status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.ESTOP
    assert status.program.outcome == ProgramOutcome.FAILED
    assert not status.spindle.on


def test_a_feed_override_slows_a_program(make_bench):
    from machine.contract import OverrideKind
    from machine.rig import Situation

    def seconds_to_finish(percent):
        bench = make_bench(Situation(work_zero_set=True))
        bench.machine.run_program(SQUARE)
        bench.after(0.1)
        bench.machine.set_override(OverrideKind.FEED, percent)
        waited = 0.0
        while bench.machine.status().state == State.RUNNING:
            bench.rig.advance(0.25)
            waited += 0.25
        return waited

    assert seconds_to_finish(50) > seconds_to_finish(100) * 1.5


def test_a_program_that_would_leave_the_table_is_refused_before_anything_moves(homed):
    """The table check: the whole program, placed at this work zero, is held
    against the edges of the table. It is the last line that goes too far."""
    before = homed.machine.status()
    travel = before.capabilities.travel['x']
    too_far = program(f'G20 G90\nM3 S10000\nG1 X1 F60\nG1 Y1\nG1 X{travel + 5}\nM5')

    with pytest.raises(RefusedError) as refused:
        homed.machine.run_program(too_far)

    assert 'past the right edge of the table' in refused.value.reason
    assert 'This cut would go' in refused.value.reason
    status = homed.settle()
    assert status.state == State.READY
    assert status.position == before.position
    assert not status.spindle.on
    assert status.program == before.program


def test_the_same_program_fits_from_a_work_zero_further_left(homed):
    """Where work zero is decides it, not the size of the cut alone."""
    reaches = program('G20 G90 M3 S10000\nG1 X4 F150')
    homed.machine.run_program(reaches)
    assert homed.settle().program.outcome == ProgramOutcome.FINISHED

    # Now with work zero 4 inches further right, where the tool has ended up
    homed.machine.set_work_zero(['x'])
    edge = homed.machine.status()
    room = edge.capabilities.table['x'][1] - edge.machine_position['x']
    homed.machine.run_program(program(f'G20 G90 M3 S10000\nG1 X{room - 0.5:.3f} F150'))
    assert homed.settle().program.outcome == ProgramOutcome.FINISHED
    homed.machine.set_work_zero(['x'])
    with pytest.raises(RefusedError, match='0.50 inches past the right edge'):
        homed.machine.run_program(program('G20 G90 M3 S10000\nG1 X1 F150'))
