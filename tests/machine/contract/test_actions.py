"""Stories for every row of the actions table: when each is allowed, and refused.

See ``plans/machine-control/contract.md``, "The actions".
"""
import pytest

from machine.contract import (
    Action, Activity, OverrideKind, ProblemKind, RefusedError, State,
)
from machine.rig import Situation
from machine.rules import STRICT
from tests.machine.helpers import LONG, SQUARE, program


def refused(status, action: Action) -> str:
    """The reason the status gives for not allowing an action ('' if allowed)."""
    availability = status.actions[action.value]
    return '' if availability.allowed else availability.reason


def test_every_action_is_listed_in_the_status(bench):
    assert set(bench.machine.status().actions) == {action.value for action in Action}


def test_a_refused_action_gives_the_reason_the_status_already_shows(bench):
    reason = refused(bench.machine.status(), Action.RESUME)
    assert reason
    with pytest.raises(RefusedError) as error:
        bench.machine.resume()
    assert error.value.reason == reason


# --- jog, jog_cancel ---

def test_jog_returns_at_once_and_the_status_shows_it_moving_then_ready(bench):
    before = bench.machine.status().position['x']
    bench.machine.jog('x', 0.5, 60)
    status = bench.machine.status()
    assert (status.state, status.activity) == (State.MOVING, Activity.JOGGING)
    status = bench.settle()
    assert status.state == State.READY
    assert status.position['x'] == pytest.approx(before + 0.5, abs=0.001)


def test_jog_while_jogging_tops_it_up(bench):
    before = bench.machine.status().position['y']
    bench.machine.jog('y', 0.25, 60)
    bench.after(0.1)
    bench.machine.jog('y', 0.25, 60)
    assert bench.settle().position['y'] == pytest.approx(before + 0.5, abs=0.001)


def test_jog_before_the_position_is_trusted_is_held_to_the_careful_speed(bench):
    careful = bench.machine.status().capabilities.careful_speed
    bench.machine.jog('x', 2, careful * 4)
    assert 0 < bench.after(0.5).feed <= careful


def test_jog_with_the_strict_policy_is_limited_until_homed(make_bench):
    bench = make_bench(policy=STRICT)
    with pytest.raises(RefusedError, match='Home first'):
        bench.machine.jog('x', 2, 30)
    bench.machine.jog('x', 0.5, 30)
    assert bench.settle().state == State.READY


def test_jog_of_an_axis_the_machine_does_not_have_is_refused(bench):
    with pytest.raises(RefusedError):
        bench.machine.jog('b', 1, 30)


def test_jog_cancel_ends_a_jog_ready(bench):
    before = bench.machine.status().position['x']
    bench.machine.jog('x', 5, 30)
    bench.after(0.5)
    bench.machine.jog_cancel()
    status = bench.settle()
    assert status.state == State.READY
    assert status.position['x'] < before + 5


def test_jog_cancel_is_always_allowed(bench):
    bench.machine.jog_cancel()
    bench.rig.drop_link()
    bench.machine.jog_cancel()


def test_jog_is_refused_while_a_program_runs(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(0.5)
    with pytest.raises(RefusedError):
        zeroed.machine.jog('x', 1, 30)


# --- pause, resume ---

def test_pause_while_jogging_is_refused_with_a_reason(bench):
    bench.machine.jog('x', 5, 30)
    assert refused(bench.after(0.2), Action.PAUSE)
    with pytest.raises(RefusedError):
        bench.machine.pause()
    bench.machine.jog_cancel()
    assert bench.settle().state == State.READY


def test_pause_holds_a_program_and_resume_carries_on(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(1)
    zeroed.machine.pause()
    held = zeroed.until(lambda s: s.state == State.PAUSED)
    assert held.spindle.on, 'a pause leaves the spindle running'
    assert zeroed.after(1).position == held.position
    zeroed.machine.resume()
    assert zeroed.until(lambda s: s.state == State.RUNNING)
    assert zeroed.settle().program.outcome.value == 'finished'


def test_pause_holds_a_plain_move(homed):
    homed.machine.jog('z', -3, 100)
    homed.settle()
    homed.machine.raise_z()
    homed.after(0.2)
    homed.machine.pause()
    assert homed.until(lambda s: s.state == State.PAUSED)
    homed.machine.resume()
    assert homed.settle().state == State.READY


def test_resume_is_refused_when_nothing_is_paused(bench):
    with pytest.raises(RefusedError):
        bench.machine.resume()


# --- stop ---

def test_stop_returns_with_the_machine_stopped_and_the_spindle_off(bench):
    bench.machine.spindle_on(10000)
    bench.machine.jog('x', 5, 30)
    bench.after(0.5)
    bench.machine.stop()
    status = bench.machine.status()
    assert status.state in (State.READY, State.ALARM)
    assert not status.spindle.on
    assert bench.after(1).position == status.position


def test_stop_is_refused_only_when_disconnected(bench):
    bench.machine.stop()
    bench.rig.drop_link()
    with pytest.raises(RefusedError):
        bench.machine.stop()


# --- unlock ---

def test_unlock_clears_an_alarm(bench):
    bench.rig.press('X/Z limit')
    bench.rig.release('X/Z limit')
    assert bench.machine.status().state == State.ALARM
    bench.machine.unlock()
    status = bench.machine.status()
    assert status.state == State.READY
    assert status.problem is None


def test_unlock_is_refused_when_there_is_no_alarm(bench):
    with pytest.raises(RefusedError):
        bench.machine.unlock()


def test_unlock_with_the_strict_policy_asks_for_homing_instead(make_bench):
    bench = make_bench(policy=STRICT)
    bench.rig.press('Y limit')
    bench.rig.release('Y limit')
    with pytest.raises(RefusedError, match='Home'):
        bench.machine.unlock()
    bench.machine.home()
    status = bench.settle()
    assert status.state == State.READY
    assert status.position_trusted


# --- home ---

def test_home_goes_quiet_then_ends_homed_and_trusted(bench):
    bench.machine.home()
    status = bench.machine.status()
    assert (status.state, status.activity) == (State.MOVING, Activity.HOMING)
    assert refused(status, Action.PAUSE)
    during = bench.after(0.3)
    assert (during.state, during.activity) == (State.MOVING, Activity.HOMING)
    status = bench.settle()
    assert status.state == State.READY
    assert status.homed and status.position_trusted


def test_home_one_axis_does_not_make_the_machine_homed(bench):
    bench.machine.home('z')
    status = bench.settle()
    assert status.state == State.READY
    assert not status.homed


def test_home_is_allowed_from_an_alarm(bench):
    bench.rig.press('X/Z limit')
    bench.rig.release('X/Z limit')
    bench.machine.home()
    assert bench.settle().state == State.READY


def test_home_is_refused_on_a_machine_that_cannot_home(make_bench):
    bench = make_bench(Situation(can_home=False))
    status = bench.machine.status()
    assert not status.capabilities.can_home
    assert refused(status, Action.HOME)
    with pytest.raises(RefusedError):
        bench.machine.home()


def test_stop_works_during_homing(bench):
    bench.machine.home()
    bench.after(0.2)
    bench.machine.stop()
    status = bench.machine.status()
    assert status.state in (State.READY, State.ALARM)
    assert not status.homed


# --- set_work_zero ---

def test_set_work_zero_makes_here_zero_for_those_axes_only(bench):
    bench.machine.set_work_zero(['x', 'y'])
    status = bench.machine.status()
    assert status.position['x'] == 0 and status.position['y'] == 0
    assert status.work_zero_set['x'] and status.work_zero_set['y']
    assert not status.work_zero_set['z']


def test_set_work_zero_is_refused_while_moving(bench):
    bench.machine.jog('x', 5, 30)
    bench.after(0.2)
    with pytest.raises(RefusedError):
        bench.machine.set_work_zero(['x'])


# --- raise_z ---

def test_raise_z_needs_the_machine_homed(bench):
    assert refused(bench.machine.status(), Action.RAISE_Z) == 'Home first'
    with pytest.raises(RefusedError):
        bench.machine.raise_z()


def test_raise_z_lifts_to_the_top(homed):
    top = homed.machine.status().machine_position['z']
    homed.machine.jog('z', -2, 100)
    homed.settle()
    homed.machine.raise_z()
    status = homed.machine.status()
    assert (status.state, status.activity) == (State.MOVING, Activity.MOVING)
    assert homed.settle().machine_position['z'] == pytest.approx(top, abs=0.01)


# --- spindle ---

def test_spindle_on_and_off(bench):
    bench.machine.spindle_on(12000)
    status = bench.machine.status()
    assert status.spindle.on and status.spindle.rpm == 12000
    bench.machine.spindle_off()
    assert not bench.machine.status().spindle.on


def test_spindle_on_outside_the_range_is_refused(bench):
    lowest, highest = bench.machine.status().capabilities.spindle_range
    with pytest.raises(RefusedError):
        bench.machine.spindle_on(highest + 1)
    with pytest.raises(RefusedError):
        bench.machine.spindle_on(lowest / 2)


def test_spindle_on_is_refused_in_an_alarm_and_off_is_not(bench):
    bench.rig.press('E-stop')
    with pytest.raises(RefusedError):
        bench.machine.spindle_on(10000)
    bench.machine.spindle_off()


# --- set_override ---

def test_set_override_only_while_a_program_runs(zeroed):
    with pytest.raises(RefusedError):
        zeroed.machine.set_override(OverrideKind.FEED, 50)
    zeroed.machine.run_program(LONG)
    zeroed.after(0.5)
    zeroed.machine.set_override(OverrideKind.FEED, 50)
    assert zeroed.machine.status().overrides.feed == 50
    with pytest.raises(RefusedError):
        zeroed.machine.set_override(OverrideKind.FEED, 1000)


# --- check_program, run_program ---

def test_check_program_reads_it_all_and_moves_nothing(bench):
    before = bench.machine.status().position
    bench.machine.check_program(SQUARE)
    status = bench.machine.status()
    assert (status.state, status.activity) == (State.RUNNING, Activity.CHECKING)
    status = bench.settle()
    assert status.state == State.READY
    assert status.program.is_check
    assert status.program.outcome.value == 'finished'
    assert status.position == before
    assert not status.spindle.on


def test_run_program_is_refused_until_every_linear_axis_has_its_zero(bench):
    bench.machine.set_work_zero(['x'])
    with pytest.raises(RefusedError) as error:
        bench.machine.run_program(SQUARE)
    assert 'y' in error.value.reason and 'z' in error.value.reason
    assert 'x,' not in error.value.reason
    bench.machine.set_work_zero(['y', 'z'])
    bench.machine.run_program(SQUARE)
    assert bench.machine.status().state == State.RUNNING


def test_run_program_with_the_strict_policy_needs_homing_too(make_bench):
    bench = make_bench(Situation(work_zero_set=True), policy=STRICT)
    with pytest.raises(RefusedError, match='Home first'):
        bench.machine.run_program(SQUARE)


def test_a_program_in_another_dialect_is_refused(zeroed):
    for start in (zeroed.machine.run_program, zeroed.machine.check_program):
        with pytest.raises(RefusedError, match='mach3'):
            start(program('G0 X1', dialect='mach3'))


def test_a_second_program_is_refused_while_one_runs(zeroed):
    zeroed.machine.run_program(LONG)
    zeroed.after(0.5)
    with pytest.raises(RefusedError):
        zeroed.machine.run_program(SQUARE)


# --- the board passage ---

def test_settings_can_be_read_and_saved_as_known_good(bench):
    settings = bench.machine.read_settings()
    assert settings and all(s.id and s.name for s in settings)
    bench.machine.save_settings()
    assert not any(s.differs for s in bench.machine.read_settings())


def test_send_raw_returns_text_and_is_refused_while_moving(bench):
    assert all(isinstance(line, str) for line in bench.machine.send_raw('hello'))
    assert isinstance(bench.machine.board_log(), list)
    bench.machine.jog('x', 5, 30)
    bench.after(0.2)
    with pytest.raises(RefusedError):
        bench.machine.send_raw('hello')


def test_a_rigged_failure_shows_as_a_problem_until_the_next_action(bench):
    bench.rig.fail_next('jog')
    bench.machine.jog('x', 1, 30)
    status = bench.settle()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.REFUSED
    bench.machine.jog('x', 0.1, 30)
    assert bench.machine.status().problem is None
