"""Stories for every state and every kind of problem.

See ``plans/machine-control/contract.md``, "States" and "Problems".
"""
import pytest

from machine.contract import (
    Action, Activity, InputKind, NotConnectedError, ProblemKind, RefusedError, State,
)
from machine.rig import Situation
from tests.machine.helpers import LONG, program


def test_a_machine_just_switched_on_is_ready_and_sure_of_nothing(bench):
    status = bench.machine.status()
    assert status.state == State.READY
    assert status.problem is None
    assert not status.homed and not status.position_trusted
    assert not any(status.work_zero_set.values())
    assert [axis.name for axis in status.axes] == list(status.position)
    assert status.input_active(InputKind.ESTOP) is False


def test_estop_while_jogging(bench):
    bench.machine.spindle_on(10000)
    bench.machine.set_work_zero(['x'])
    bench.machine.jog('x', 5, 30)
    bench.after(0.5)
    bench.rig.press('E-stop')
    status = bench.machine.status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.ESTOP
    assert not status.position_trusted
    assert not status.work_zero_set['x'], 'work zero is lost with the position'
    assert not status.spindle.on
    assert status.input_named('E-stop').active
    assert bench.after(1).position == status.position, 'it has stopped'

    for refused in (bench.machine.unlock, bench.machine.home):
        with pytest.raises(RefusedError, match='E-stop'):
            refused()

    bench.rig.release('E-stop')
    assert bench.machine.status().state == State.ALARM, 'releasing it clears nothing'
    bench.machine.unlock()
    status = bench.machine.status()
    assert status.state == State.READY
    assert status.problem is None
    assert not status.position_trusted


def test_estop_while_homed_leaves_it_homed_but_not_trusted(homed):
    homed.rig.press('E-stop')
    homed.rig.release('E-stop')
    homed.machine.unlock()
    status = homed.machine.status()
    assert not status.position_trusted
    assert status.actions[Action.RAISE_Z.value].allowed is False


def test_a_limit_hit_mid_move(homed):
    homed.machine.jog('x', 5, 100)
    homed.after(0.5)
    homed.rig.press('X/Z limit')
    status = homed.machine.status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.LIMIT
    assert not status.position_trusted
    assert status.input_named('X/Z limit').kind == InputKind.LIMIT
    assert status.input_named('X/Z limit').active


def test_a_move_off_the_table_on_a_homed_machine(homed):
    travel = homed.machine.status().capabilities.travel['x']
    homed.machine.jog('x', travel + 5, 100)
    status = homed.settle()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.OFF_TABLE
    assert status.position_trusted
    homed.machine.jog('x', 1, 100)
    assert homed.machine.status().problem is None, 'gone at the next accepted action'


def test_homing_that_does_not_find_its_switch(bench):
    bench.rig.fail_next('home')
    bench.machine.home()
    status = bench.settle()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.HOMING_FAILED
    assert not status.homed and not status.position_trusted


def test_homing_is_quiet_but_not_disconnected(bench):
    bench.machine.home()
    heard = []
    bench.machine.subscribe(heard.append)
    first = bench.after(0.2)
    second = bench.after(0.2)
    assert first.state == second.state == State.MOVING
    assert first.activity == Activity.HOMING
    assert second.as_of == first.as_of, 'nothing new is said while homing'
    assert heard == []
    assert bench.settle().state == State.READY
    assert heard and heard[-1].state == State.READY


def test_link_dropped_while_running_a_program(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(1)
    zeroed.rig.drop_link()
    status = zeroed.machine.status()
    assert status.state == State.DISCONNECTED
    assert status.problem.kind == ProblemKind.LINK_LOST
    assert 'E-stop' in status.problem.sentence
    assert status.program.outcome.value == 'failed'
    with pytest.raises(NotConnectedError):
        zeroed.machine.jog('x', 1, 30)
    assert not status.actions[Action.STOP.value].allowed
    assert status.actions[Action.JOG_CANCEL.value].allowed

    zeroed.rig.restore_link()
    status = zeroed.settle()
    assert status.state not in (State.RUNNING, State.DISCONNECTED)
    assert not status.position_trusted
    assert not any(status.work_zero_set.values())


def test_a_program_the_machine_refuses_part_way(zeroed):
    """A line that passes the checks before a cut, and that the board will not
    take: the checks cannot know everything a board refuses."""
    zeroed.rig.fail_program_at(4)
    zeroed.machine.run_program(program('G20 G90\nM3 S10000\nG1 X1 F30\nG1 Y1\nM5'))
    status = zeroed.settle()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.PROGRAM_ERROR
    assert status.problem.line == 4
    assert status.problem.line_text == 'G1 Y1'
    assert status.problem.raw


def test_a_program_with_a_fault_is_refused_before_anything_moves(zeroed):
    """The checks before a cut: the same list the site runs before a download."""
    before = zeroed.machine.status()
    for gcode, said in [
        ('G20 G90\nM3 S10000\nG1 X1 F30\nthis is not g-code\nM5', 'cannot be read'),
        ('G20 G90\nG1 X1 F30', 'A cut with the spindle off'),
        ('G20 G90\nM3 S10000\nG1 X1', 'no feed set'),
        ('G20 G90\nM3 S10000\nG2 X2 Y0.1 I1 J0 F60', 'not the same distance from both its ends'),
        ('G20 G90\nM3 S90000\nG1 X1 F30', 'The spindle speed is 90000 RPM'),
    ]:
        with pytest.raises(RefusedError) as refused:
            zeroed.machine.run_program(program(gcode))
        assert said in refused.value.reason, gcode
    status = zeroed.settle()
    assert status.position == before.position and status.program == before.program


def test_a_machine_found_already_moving_is_reported_and_can_be_stopped(make_bench):
    bench = make_bench(Situation(moving=True))
    status = bench.machine.status()
    assert status.state == State.MOVING
    assert status.actions[Action.STOP.value].allowed
    assert bench.after(0.5).position != status.position
    bench.machine.stop()
    assert bench.machine.status().state in (State.READY, State.ALARM)


def test_listeners_hear_at_least_five_times_a_second_while_moving(bench):
    heard = []
    end = bench.machine.subscribe(heard.append)
    bench.machine.jog('x', 1, 30)
    bench.after(1)
    assert len(heard) >= 5
    end()
    count = len(heard)
    bench.after(0.5)
    assert len(heard) == count


def test_a_machine_with_a_probe_lists_it(make_bench):
    bench = make_bench(Situation(has_probe=True))
    status = bench.machine.status()
    assert status.capabilities.has_probe
    assert status.input_named('Probe').kind == InputKind.PROBE
    bench.rig.press('Probe')
    assert bench.machine.status().input_named('Probe').active
    assert bench.machine.status().state == State.READY
