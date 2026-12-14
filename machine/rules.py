"""What is allowed: the rules of the contract, written once.

Given a ``MachineStatus`` and an action (with what it was given), the answer is
allowed, or the reason not. Pure: nothing here talks to a machine.

- The fake machine and the mapper both call ``require`` before doing anything, and
  both fill ``status.actions`` from ``availability``. So the two cannot disagree.
- Written in the contract's states only. If a rule seems to need a board's own
  state, the mapper's translation of that state is what is wrong, not the rule.
- The judgment calls are the ``Policy``. Changing a policy value is never a
  contract change: nothing above the line looks at the policy, only at
  ``status.actions``.

The table these rules implement is in ``plans/machine-control/contract.md``, under
"The actions".
"""
from dataclasses import dataclass
from typing import Dict, List, Optional

from pydantic import BaseModel

from machine.contract import (
    Action, ActionAvailability, Activity, AxisKind, HomeRequest, InputKind, JogRequest,
    MachineStatus, NotConnectedError, OverrideRequest, Program, RefusedError,
    SpindleRequest, State, WorkZeroRequest,
)

OVERRIDE_RANGE = (10, 200)  # percent

NOT_CONNECTED = 'Not connected to the machine'


@dataclass(frozen=True)
class Policy:
    """The rules we expect to change our minds about. The defaults are the starting
    values: they assume the machine may be used without homing."""

    # What a program needs before it will run: work zero on every linear axis.
    # Stricter: homed as well.
    program_needs_homed: bool = False
    # Longest jog (inches) while the position is not trusted. None: no limit.
    untrusted_jog_limit: Optional[float] = None
    # Fastest jog while the position is not trusted. None: the machine's careful
    # speed. A number can only make it slower.
    untrusted_jog_speed: Optional[float] = None
    # Must the machine be homed again after an alarm. False: unlock is enough.
    rehome_after_alarm: bool = False
    # Longest single jog (inches) while a jog button is held.
    held_jog_step: float = 0.25


# The stricter column of the policy table, for when homing is known to work well.
STRICT = Policy(program_needs_homed=True, untrusted_jog_limit=1.0, rehome_after_alarm=True)


def judge(status: MachineStatus, action: Action, request: Optional[BaseModel] = None,
          policy: Policy = Policy()) -> Optional[str]:
    """None when the action is allowed, or the reason it is not.

    Without ``request`` the answer is about the action in general (what
    ``status.actions`` shows); with it, about this particular request too.
    """
    return _RULES[action](status, request, policy)


def require(status: MachineStatus, action: Action, request: Optional[BaseModel] = None,
            policy: Policy = Policy()) -> None:
    """Raise ``RefusedError`` with the reason unless the action is allowed."""
    reason = judge(status, action, request, policy)
    if reason is None:
        return
    if status.state == State.DISCONNECTED:
        raise NotConnectedError(action, reason)
    raise RefusedError(action, reason)


def availability(status: MachineStatus,
                 policy: Policy = Policy()) -> Dict[str, ActionAvailability]:
    """What ``status.actions`` holds: every action, allowed or the reason not."""
    result = {}
    for action in Action:
        reason = judge(status, action, None, policy)
        result[action.value] = ActionAvailability(allowed=reason is None, reason=reason)
    return result


def jog_speed(status: MachineStatus, request: JogRequest,
              policy: Policy = Policy()) -> float:
    """The speed a jog is actually made at: what was asked, held to the axis's top
    speed and, while the position is not trusted, to the careful speed."""
    speed = request.speed
    top = status.capabilities.top_speed.get(request.axis.lower())
    if top:
        speed = min(speed, top)
    if not status.position_trusted:
        speed = min(speed, status.capabilities.careful_speed)
        if policy.untrusted_jog_speed is not None:
            speed = min(speed, policy.untrusted_jog_speed)
    return speed


def axes_needing_zero(status: MachineStatus) -> List[str]:
    """The linear axes whose work zero a program still needs."""
    return [axis.name for axis in status.axes
            if axis.kind == AxisKind.LINEAR and not status.work_zero_set.get(axis.name)]


# --- Shared reasons ---

def _not_ready(status: MachineStatus) -> Optional[str]:
    """Why the machine will not take a new action, or None when it is ready."""
    if status.state == State.READY:
        return None
    return {
        State.DISCONNECTED: NOT_CONNECTED,
        State.ALARM: 'Clear the alarm first',
        State.MOVING: 'Homing is under way' if status.activity == Activity.HOMING
        else 'The machine is moving',
        State.RUNNING: 'A program is running',
        State.PAUSED: 'The machine is paused',
    }[status.state]


def _disconnected(status: MachineStatus) -> Optional[str]:
    return NOT_CONNECTED if status.state == State.DISCONNECTED else None


def _estop(status: MachineStatus) -> Optional[str]:
    return 'Release the E-stop first' if status.input_active(InputKind.ESTOP) else None


def _unknown_axes(status: MachineStatus, names: List[str]) -> Optional[str]:
    unknown = [name for name in names if status.axis(name) is None]
    if unknown:
        return f"This machine has no {', '.join(unknown)} axis"
    return None


def _dialect(status: MachineStatus, program: Program) -> Optional[str]:
    wanted = status.capabilities.dialect
    if program.dialect != wanted:
        return (f'This program was written for {program.dialect}; '
                f'this machine needs {wanted}')
    return None


# --- One rule per action ---

def _stop(status, request, policy):
    return _disconnected(status)


def _pause(status, request, policy):
    if status.state == State.RUNNING:
        return None
    if status.state == State.MOVING:
        if status.activity == Activity.JOGGING:
            return 'A jog cannot be paused. Let go of the button, or use Stop'
        if status.activity == Activity.HOMING:
            return 'Homing cannot be paused. Use Stop'
        return None
    return _disconnected(status) or 'Nothing is moving'


def _resume(status, request, policy):
    if status.state == State.PAUSED:
        return None
    return _disconnected(status) or 'Nothing is paused'


def _unlock(status, request, policy):
    if status.state != State.ALARM:
        return _disconnected(status) or 'There is no alarm to clear'
    if policy.rehome_after_alarm and status.capabilities.can_home:
        return _estop(status) or 'Home the machine to clear the alarm'
    return _estop(status)


def _home(status, request: Optional[HomeRequest], policy):
    if status.state not in (State.READY, State.ALARM):
        return _not_ready(status)
    if not status.capabilities.can_home:
        return 'This machine cannot home'
    if request is not None and request.axis is not None:
        unknown = _unknown_axes(status, [request.axis])
        if unknown:
            return unknown
    return _estop(status)


def _jog(status, request: Optional[JogRequest], policy):
    jogging = status.state == State.MOVING and status.activity == Activity.JOGGING
    if not jogging:
        not_ready = _not_ready(status)
        if not_ready:
            return not_ready
    if request is None:
        return None
    unknown = _unknown_axes(status, [request.axis])
    if unknown:
        return unknown
    if request.distance == 0:
        return 'A jog needs a distance'
    limit = policy.untrusted_jog_limit
    linear = status.axis(request.axis).kind == AxisKind.LINEAR
    if (limit is not None and linear and not status.position_trusted
            and abs(request.distance) > limit):
        return f'Home first: until then a jog can be at most {limit:g} inch'
    return None


def _jog_cancel(status, request, policy):
    return None


def _set_work_zero(status, request: Optional[WorkZeroRequest], policy):
    not_ready = _not_ready(status)
    if not_ready:
        return not_ready
    if request is not None:
        return _unknown_axes(status, request.axes)
    return None


def _raise_z(status, request, policy):
    not_ready = _not_ready(status)
    if not_ready:
        return not_ready
    if status.axis('z') is None:
        return 'This machine has no z axis'
    if not (status.homed and status.position_trusted):
        return 'Home first'
    return None


def _spindle_on(status, request: Optional[SpindleRequest], policy):
    not_ready = _not_ready(status)
    if not_ready:
        return not_ready
    if request is not None:
        lowest, highest = status.capabilities.spindle_range
        if not lowest <= request.rpm <= highest:
            return f'The spindle runs from {lowest:g} to {highest:g} RPM'
    return None


def _spindle_off(status, request, policy):
    return _disconnected(status)


def _set_override(status, request: Optional[OverrideRequest], policy):
    if status.state not in (State.RUNNING, State.PAUSED):
        return _disconnected(status) or 'No program is running'
    if not status.capabilities.has_overrides:
        return 'This machine has no overrides'
    if request is not None:
        lowest, highest = OVERRIDE_RANGE
        if not lowest <= request.percent <= highest:
            return f'An override is from {lowest} to {highest} percent'
    return None


def _check_program(status, request: Optional[Program], policy):
    not_ready = _not_ready(status)
    if not_ready:
        return not_ready
    if not status.capabilities.can_check_program:
        return 'This machine cannot check a program'
    if request is not None:
        return _dialect(status, request)
    return None


def _run_program(status, request: Optional[Program], policy):
    not_ready = _not_ready(status)
    if not_ready:
        return not_ready
    if request is not None:
        wrong_dialect = _dialect(status, request)
        if wrong_dialect:
            return wrong_dialect
    if policy.program_needs_homed and not (status.homed and status.position_trusted):
        return 'Home first'
    to_set = axes_needing_zero(status)
    if to_set:
        return f"Set work zero first: {', '.join(to_set)} still to set"
    if request is not None and request.reach:
        return _off_table(status, request.reach)
    return None


# What lies past each end of an axis, lowest then highest
_EDGES = {
    'x': ('past the left edge of the table', 'past the right edge of the table'),
    'y': ('past the front edge of the table', 'past the back edge of the table'),
    'z': ('below the bottom of its travel', 'above the top of its travel'),
}
TABLE_TOLERANCE = 0.001  # inches


def _off_table(status: MachineStatus, reach: Dict[str, List[float]]) -> Optional[str]:
    """The table check: the whole program, placed at the work zero the machine
    has now, must lie inside the table. Judged only on a machine that knows
    where it is: homed, and its position trusted. The reason names the edge
    passed by the most."""
    if not (status.homed and status.position_trusted):
        return None
    worst = (TABLE_TOLERANCE, None)
    for axis, (below, above) in _EDGES.items():
        edges = status.capabilities.table.get(axis)
        if not edges or axis not in reach:
            continue
        # Where work zero is on the table, on this axis
        zero = status.machine_position[axis] - status.position[axis]
        for past, where in ((edges[0] - (zero + reach[axis][0]), below),
                            ((zero + reach[axis][1]) - edges[1], above)):
            if past > worst[0]:
                worst = (past, where)
    if worst[1] is None:
        return None
    return f'This cut would go {worst[0]:.2f} inches {worst[1]}. Move the stock or work zero'


def _board(status, request, policy):
    if status.state in (State.READY, State.ALARM):
        return None
    return _not_ready(status)


_RULES = {
    Action.STOP: _stop,
    Action.PAUSE: _pause,
    Action.RESUME: _resume,
    Action.UNLOCK: _unlock,
    Action.HOME: _home,
    Action.JOG: _jog,
    Action.JOG_CANCEL: _jog_cancel,
    Action.SET_WORK_ZERO: _set_work_zero,
    Action.RAISE_Z: _raise_z,
    Action.SPINDLE_ON: _spindle_on,
    Action.SPINDLE_OFF: _spindle_off,
    Action.SET_OVERRIDE: _set_override,
    Action.CHECK_PROGRAM: _check_program,
    Action.RUN_PROGRAM: _run_program,
    Action.READ_SETTINGS: _board,
    Action.SAVE_SETTINGS: _board,
    Action.SEND_RAW: _board,
}
