"""The rules: every row of the actions table, allowed and refused, and every
policy value both ways. Pure: a status made by hand, no machine."""
import pytest

from machine.contract import (
    Action, Activity, HomeRequest, JogRequest, NotConnectedError, OverrideKind,
    OverrideRequest, RefusedError, SpindleRequest, State, WorkZeroRequest,
)
from machine.rules import STRICT, Policy, availability, jog_speed, judge, require
from tests.machine.helpers import make_status, program

READY = dict(state=State.READY)
ALARM = dict(state=State.ALARM)
JOGGING = dict(state=State.MOVING, activity=Activity.JOGGING)
HOMING = dict(state=State.MOVING, activity=Activity.HOMING)
PLAIN_MOVE = dict(state=State.MOVING, activity=Activity.MOVING)
RUNNING = dict(state=State.RUNNING, activity=Activity.RUNNING)
CHECKING = dict(state=State.RUNNING, activity=Activity.CHECKING)
PAUSED = dict(state=State.PAUSED, activity=Activity.RUNNING)
DISCONNECTED = dict(state=State.DISCONNECTED)
EVERY = [READY, ALARM, JOGGING, HOMING, PLAIN_MOVE, RUNNING, CHECKING, PAUSED, DISCONNECTED]

TRUSTED = dict(homed=True, position_trusted=True)
ZEROED = dict(work_zero_set={'x': True, 'y': True, 'z': True, 'a': False})


def allowed_in(action: Action, **common):
    """The situations (from EVERY) in which the action is allowed."""
    return [s for s in EVERY if judge(make_status(**common, **s), action) is None]


# --- The table, row by row: (action, extra status, where it is allowed) ---

TABLE = [
    (Action.STOP, {}, [READY, ALARM, JOGGING, HOMING, PLAIN_MOVE, RUNNING, CHECKING, PAUSED]),
    (Action.PAUSE, {}, [PLAIN_MOVE, RUNNING, CHECKING]),
    (Action.RESUME, {}, [PAUSED]),
    (Action.UNLOCK, {}, [ALARM]),
    (Action.HOME, {}, [READY, ALARM]),
    (Action.JOG, {}, [READY, JOGGING]),
    (Action.JOG_CANCEL, {}, EVERY),
    (Action.SET_WORK_ZERO, {}, [READY]),
    (Action.RAISE_Z, TRUSTED, [READY]),
    (Action.SPINDLE_ON, {}, [READY]),
    (Action.SPINDLE_OFF, {}, [READY, ALARM, JOGGING, HOMING, PLAIN_MOVE, RUNNING, CHECKING, PAUSED]),
    (Action.SET_OVERRIDE, {}, [RUNNING, CHECKING, PAUSED]),
    (Action.CHECK_PROGRAM, {}, [READY]),
    (Action.RUN_PROGRAM, ZEROED, [READY]),
    (Action.READ_SETTINGS, {}, [READY, ALARM]),
    (Action.SAVE_SETTINGS, {}, [READY, ALARM]),
    (Action.SEND_RAW, {}, [READY, ALARM]),
]


def test_the_table_covers_every_action():
    assert {row[0] for row in TABLE} == set(Action)


@pytest.mark.parametrize('action, common, where', TABLE, ids=[row[0].value for row in TABLE])
def test_each_action_is_allowed_exactly_where_the_table_says(action, common, where):
    assert allowed_in(action, **common) == where


@pytest.mark.parametrize('action', list(Action))
def test_every_refusal_has_a_reason_for_the_student(action):
    for situation in EVERY:
        reason = judge(make_status(**situation), action)
        assert reason is None or (isinstance(reason, str) and len(reason) > 5)


def test_availability_lists_every_action_with_the_same_answer_as_judge():
    status = make_status(**ALARM, estop=True)
    listed = availability(status)
    assert set(listed) == {action.value for action in Action}
    for action in Action:
        reason = judge(status, action)
        assert listed[action.value].allowed == (reason is None)
        assert listed[action.value].reason == reason
    assert status.actions == listed


def test_require_raises_with_the_reason_and_says_when_it_is_the_link():
    with pytest.raises(RefusedError) as error:
        require(make_status(), Action.RESUME)
    assert error.value.reason == 'Nothing is paused'
    assert error.value.action == Action.RESUME
    with pytest.raises(NotConnectedError):
        require(make_status(**DISCONNECTED), Action.STOP)
    require(make_status(), Action.JOG, JogRequest(axis='x', distance=1, speed=30))


# --- The conditions beyond the state ---

def test_unlock_and_home_wait_for_the_estop_to_be_released():
    pressed = make_status(**ALARM, estop=True)
    assert 'E-stop' in judge(pressed, Action.UNLOCK)
    assert 'E-stop' in judge(pressed, Action.HOME)
    assert judge(make_status(**ALARM), Action.UNLOCK) is None


def test_home_needs_a_machine_that_can_home_and_an_axis_it_has():
    cannot = make_status(capabilities={'can_home': False})
    assert judge(cannot, Action.HOME) == 'This machine cannot home'
    assert judge(make_status(), Action.HOME, HomeRequest(axis='z')) is None
    assert judge(make_status(), Action.HOME, HomeRequest()) is None
    assert 'no q axis' in judge(make_status(), Action.HOME, HomeRequest(axis='q'))


def test_pause_says_why_not_while_jogging_or_homing():
    assert 'jog' in judge(make_status(**JOGGING), Action.PAUSE).lower()
    assert 'Homing' in judge(make_status(**HOMING), Action.PAUSE)


def test_jog_needs_an_axis_it_has_and_a_distance():
    status = make_status()
    assert judge(status, Action.JOG, JogRequest(axis='X', distance=-1, speed=30)) is None
    assert 'no b axis' in judge(status, Action.JOG, JogRequest(axis='b', distance=1, speed=30))
    assert judge(status, Action.JOG, JogRequest(axis='x', distance=0, speed=30))


def test_set_work_zero_needs_axes_it_has():
    assert judge(make_status(), Action.SET_WORK_ZERO, WorkZeroRequest(axes=['x', 'y'])) is None
    assert judge(make_status(), Action.SET_WORK_ZERO, WorkZeroRequest(axes=['x', 'w']))


def test_raise_z_needs_homed_and_trusted_whatever_the_policy():
    for flags in ({}, {'homed': True}, {'position_trusted': True}):
        assert judge(make_status(**flags), Action.RAISE_Z) == 'Home first'
    assert judge(make_status(**TRUSTED), Action.RAISE_Z) is None


def test_spindle_on_needs_a_speed_in_range():
    status = make_status()
    assert judge(status, Action.SPINDLE_ON, SpindleRequest(rpm=6000)) is None
    assert judge(status, Action.SPINDLE_ON, SpindleRequest(rpm=24000)) is None
    assert '6000 to 24000' in judge(status, Action.SPINDLE_ON, SpindleRequest(rpm=30000))
    assert judge(status, Action.SPINDLE_ON, SpindleRequest(rpm=100))


def test_set_override_needs_a_machine_with_overrides_and_a_sensible_percent():
    running = make_status(**RUNNING)
    feed = OverrideRequest(kind=OverrideKind.FEED, percent=50)
    assert judge(running, Action.SET_OVERRIDE, feed) is None
    assert judge(running, Action.SET_OVERRIDE,
                 OverrideRequest(kind=OverrideKind.SPINDLE, percent=500))
    without = make_status(**RUNNING, capabilities={'has_overrides': False})
    assert judge(without, Action.SET_OVERRIDE) == 'This machine has no overrides'


def test_check_program_needs_a_machine_that_can_check_and_the_right_dialect():
    assert judge(make_status(), Action.CHECK_PROGRAM, program('G0 X1')) is None
    assert 'mach3' in judge(make_status(), Action.CHECK_PROGRAM,
                            program('G0 X1', dialect='mach3'))
    cannot = make_status(capabilities={'can_check_program': False})
    assert judge(cannot, Action.CHECK_PROGRAM)


def test_run_program_needs_work_zero_on_every_linear_axis_and_the_right_dialect():
    assert judge(make_status(**ZEROED), Action.RUN_PROGRAM, program('G0 X1')) is None
    only_x = make_status(work_zero_set={'x': True, 'y': False, 'z': False, 'a': False})
    assert judge(only_x, Action.RUN_PROGRAM) == 'Set work zero first: y, z still to set'
    assert 'mach3' in judge(make_status(**ZEROED), Action.RUN_PROGRAM,
                            program('G0 X1', dialect='mach3'))


# --- The table check ---

def on_the_table(reach, at=None, homed=True):
    """The reason a program with this reach is refused, on a machine whose work
    zero is at machine X5 Y5 Z-1 (or `at`), with a table X 0-22, Y 0-32, Z -5.5-0."""
    zero = at or {'x': 5.0, 'y': 5.0, 'z': -1.0}
    status = make_status(
        **ZEROED, **(TRUSTED if homed else {}),
        position={'x': 0.0, 'y': 0.0, 'z': 0.0, 'a': 0.0},
        machine_position={**zero, 'a': 0.0})
    asked = program('G0 X1').model_copy(update={'reach': reach})
    return judge(status, Action.RUN_PROGRAM, asked)


FITS = {'x': [0.0, 10.0], 'y': [0.0, 9.0], 'z': [-0.5, 0.5]}


def test_a_program_that_stays_on_the_table_may_run():
    assert on_the_table(FITS) is None
    assert on_the_table({'x': [-5.0, 17.0], 'y': [-5.0, 27.0], 'z': [-4.5, 1.0]}) is None


@pytest.mark.parametrize('axis, reach, said', [
    ('x', [0.0, 18.2], '1.20 inches past the right edge of the table'),
    ('x', [-6.0, 1.0], '1.00 inches past the left edge of the table'),
    ('y', [0.0, 30.0], '3.00 inches past the back edge of the table'),
    ('y', [-5.5, 1.0], '0.50 inches past the front edge of the table'),
    ('z', [-5.0, 0.5], '0.50 inches below the bottom of its travel'),
    ('z', [-0.5, 1.25], '0.25 inches above the top of its travel'),
])
def test_a_program_that_would_leave_the_table_is_refused_with_the_edge_and_how_far(axis, reach, said):
    assert on_the_table({**FITS, axis: reach}) == f'This cut would go {said}. Move the stock or work zero'


def test_the_edge_passed_by_the_most_is_the_one_named():
    assert 'past the back edge' in on_the_table({**FITS, 'x': [0.0, 18.0], 'y': [0.0, 30.0]})


def test_the_same_reach_fits_or_not_by_where_work_zero_is():
    assert on_the_table(FITS, at={'x': 15.0, 'y': 5.0, 'z': -1.0}) is not None
    assert on_the_table(FITS, at={'x': 12.0, 'y': 5.0, 'z': -1.0}) is None


def test_a_machine_that_has_not_been_homed_cannot_judge_the_table():
    """Its machine positions are measured from wherever it was switched on."""
    assert on_the_table({**FITS, 'x': [0.0, 99.0]}, homed=False) is None


def test_an_axis_whose_edges_are_not_known_is_not_judged():
    status = make_status(**ZEROED, **TRUSTED, capabilities={'table': {'x': None}})
    asked = program('G0 X1').model_copy(update={'reach': {'x': [0.0, 99.0], 'y': [0.0, 99.0]}})
    assert judge(status, Action.RUN_PROGRAM, asked) is None


def test_with_no_program_in_hand_the_table_is_not_judged():
    assert judge(make_status(**ZEROED, **TRUSTED), Action.RUN_PROGRAM) is None


# --- Policy: each value, both ways ---

def test_policy_what_a_program_needs():
    not_homed = make_status(**ZEROED)
    homed = make_status(**ZEROED, **TRUSTED)
    assert judge(not_homed, Action.RUN_PROGRAM, policy=Policy()) is None
    assert judge(not_homed, Action.RUN_PROGRAM, policy=STRICT) == 'Home first'
    assert judge(homed, Action.RUN_PROGRAM, policy=STRICT) is None


def test_policy_longest_jog_while_the_position_is_not_trusted():
    long = JogRequest(axis='x', distance=-2, speed=30)
    short = JogRequest(axis='x', distance=0.5, speed=30)
    turn = JogRequest(axis='a', distance=90, speed=360)
    untrusted, trusted = make_status(), make_status(**TRUSTED)
    assert judge(untrusted, Action.JOG, long, Policy()) is None
    assert 'at most 1 inch' in judge(untrusted, Action.JOG, long, STRICT)
    assert judge(untrusted, Action.JOG, short, STRICT) is None
    assert judge(untrusted, Action.JOG, turn, STRICT) is None, 'degrees are not inches'
    assert judge(trusted, Action.JOG, long, STRICT) is None


def test_policy_fastest_jog_while_the_position_is_not_trusted():
    fast = JogRequest(axis='x', distance=1, speed=500)
    untrusted, trusted = make_status(), make_status(**TRUSTED)
    assert jog_speed(untrusted, fast, Policy()) == 30, 'the careful speed'
    assert jog_speed(untrusted, fast, Policy(untrusted_jog_speed=10)) == 10
    assert jog_speed(untrusted, fast, Policy(untrusted_jog_speed=90)) == 30, 'only slower'
    assert jog_speed(trusted, fast, Policy(untrusted_jog_speed=10)) == 200, 'the top speed'
    slow = JogRequest(axis='x', distance=1, speed=5)
    assert jog_speed(untrusted, slow) == 5


def test_policy_homing_again_after_an_alarm():
    alarm = make_status(**ALARM)
    assert judge(alarm, Action.UNLOCK, policy=Policy()) is None
    assert 'Home' in judge(alarm, Action.UNLOCK, policy=STRICT)
    assert judge(alarm, Action.HOME, policy=STRICT) is None
    cannot_home = make_status(**ALARM, capabilities={'can_home': False})
    assert judge(cannot_home, Action.UNLOCK, policy=STRICT) is None, 'or it could never leave'


def test_policy_longest_jog_while_a_button_is_held_has_a_starting_value():
    assert Policy().held_jog_step == 0.25
    assert Policy(held_jog_step=0.1).held_jog_step == 0.1
