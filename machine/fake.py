"""The fake machine: the contract in plain Python, with no board and no grblHAL.

Everything above the contract is built and tested against this. It is a machine
like ours (X, Y, Z in inches and A in degrees, an "X/Z limit" and a "Y limit"
input, an E-stop, homing one axis at a time), and it can be made to misbehave
through the rig (``machine/rig.py``), which it also implements.

It is awkward in the ways a real board is documented to be, so the screen is built
for them:

- it says nothing while homing, then reports where it ended;
- it takes program lines in ahead of the tool, so a bad line is refused while an
  earlier one is still being carried out, and "finished" comes only when the
  motion has ended;
- a program that fails stops what was still queued and turns the spindle off;
- it can be started already moving.

Time comes from a clock. ``ManualClock`` (tests) moves only when the rig's
``advance`` is called; ``RealClock`` follows the wall clock, and ``start()`` runs a
thread that keeps listeners told.

Imports: the contract, the rules, the rig, ``src/utils/units.py``.
"""
import math
import re
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Deque, Dict, List, Optional, Tuple

from machine import rules
from machine.contract import (
    Action, Activity, Axis, AxisKind, BoardInfo, BoardSetting, Capabilities,
    GoToRequest, HomeRequest, InputKind, JogRequest, Machine, MachineInput, MachineKind,
    MachineStatus, OverrideKind, OverrideRequest, Overrides, ProbeRequest, Problem,
    ProblemKind, Program, ProgramOutcome, ProgramProgress, RawRequest, Spindle, SpindleRequest,
    State, StatusListener, WorkZeroAtRequest, WorkZeroRequest, probe_no_touch, problem,
)
from machine.precut import checked
from machine.rig import Rig, Situation
from machine.rules import Policy
from src.utils.units import mm_to_inches

# How this pretend machine is built. Made-up numbers of about the right size; the
# real ones are measured at bring-up and live in the mapper's profile.
TRAVEL = {'x': (0.0, 22.0), 'y': (0.0, 32.0), 'z': (-5.5, 0.0)}  # machine coordinates
HOME = {'x': 0.0, 'y': 0.0, 'z': 0.0}
HOMING_ORDER = ('z', 'x', 'y')
SWITCH_INPUT = {'x': 'X/Z limit', 'z': 'X/Z limit', 'y': 'Y limit'}
SWITCH_PAST_TRAVEL = 0.1    # inches beyond either end of travel where a switch closes
START = {'x': 5.0, 'y': 5.0, 'z': -1.0, 'a': 0.0}
TOP_SPEED = {'x': 200.0, 'y': 200.0, 'z': 100.0, 'a': 3600.0}
CAREFUL_SPEED = 30.0
HOMING_SPEED = 60.0
PROBE_SPEEDS = (3.0, 1.0)    # the first touch and the second, inches a minute
PROBE_LIFTS = (0.08, 0.5)    # between the touches, and clear of the puck after
SPINDLE_RANGE = (6000.0, 24000.0)
DIALECT = 'grblhal'

LINES_AHEAD = 12            # program lines taken in ahead of the one being carried out
CHECK_LINES_A_SECOND = 500
ARC_TOLERANCE = 0.002       # inches by which an arc's end may miss its circle
LOG_LINES = 500
TICK = 0.05                 # seconds of machine time between looks at the clock

_WORD = re.compile(r'([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))')
_COMMENT = re.compile(r'\([^)]*\)|;.*$')


# --- Clocks ---

class RealClock:
    """The wall clock, optionally faster."""

    def __init__(self, speed: float = 1.0):
        self.speed = speed
        self._started = time.monotonic()

    def now(self) -> float:
        return (time.monotonic() - self._started) * self.speed

    def wall(self) -> datetime:
        return datetime.now(timezone.utc)


class ManualClock:
    """A clock that moves only when told to. For tests."""

    def __init__(self):
        self._now = 0.0
        self._epoch = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def now(self) -> float:
        return self._now

    def wall(self) -> datetime:
        return self._epoch + timedelta(seconds=self._now)

    def move(self, seconds: float) -> None:
        self._now += seconds


# --- What is queued ---

@dataclass
class _Step:
    """One thing the machine has been given to do, in order."""
    target: Optional[Dict[str, float]] = None  # machine coordinates at the end
    arc: Optional[Tuple[float, float, float, float, float]] = None  # cx, cy, r, start angle, sweep
    feed: float = 0.0                # inches a minute
    duration: float = 0.0            # seconds, at 100 percent
    spindle: Optional[float] = None  # set at the start: RPM, or 0 for off
    line: int = 0                    # the program line it came from
    homes: Optional[str] = None      # the axis this step homes
    then: Optional[Callable[[], None]] = None  # called once it is done
    elapsed: float = 0.0
    start: Optional[Dict[str, float]] = None


@dataclass
class _Run:
    """A program being worked through, or the last one."""
    program: Program
    is_check: bool
    started_at: datetime
    lines: List[str]
    fail_at: Optional[int]
    taken: int = 0      # lines taken in so far
    reached: int = 0    # the line being carried out
    ended: bool = False  # the program's own end was read
    outcome: ProgramOutcome = ProgramOutcome.RUNNING
    # Modal state while reading
    inches: bool = True
    absolute: bool = True
    motion: int = 0
    feed: Optional[float] = None
    rpm: float = 0.0
    spindle_on: bool = False  # as it will be when the queue has been carried out
    planned: Dict[str, float] = field(default_factory=dict)  # where the queue ends


class _LineRefused(Exception):
    """The machine will not take this program line."""


class _OffTable(Exception):
    """A program line would leave the table."""


class FakeMachine(Machine, Rig):

    def __init__(self, situation: Situation = Situation(), policy: Policy = Policy(),
                 clock=None, dialect: str = DIALECT):
        self._clock = clock or RealClock()
        self._policy = policy
        self._lock = threading.RLock()
        self._listeners: List[StatusListener] = []
        self._ticker: Optional[threading.Thread] = None
        self._closing = threading.Event()

        self._axes = [Axis(name='x', kind=AxisKind.LINEAR), Axis(name='y', kind=AxisKind.LINEAR),
                      Axis(name='z', kind=AxisKind.LINEAR), Axis(name='a', kind=AxisKind.ROTARY)]
        self._capabilities = Capabilities(
            can_home=situation.can_home, homes_one_axis_at_a_time=True,
            has_probe=situation.has_probe, has_overrides=True, can_check_program=True,
            dialect=dialect,
            travel={'x': 22.0, 'y': 32.0, 'z': 5.5, 'a': None},
            table={name: list(ends) for name, ends in TRAVEL.items()},
            spindle_range=list(SPINDLE_RANGE), careful_speed=CAREFUL_SPEED,
            top_speed=dict(TOP_SPEED), held_jog_step=policy.held_jog_step,
        )
        self._pressed = {'X/Z limit': False, 'Y limit': False, 'E-stop': False}
        self._input_kinds = {'X/Z limit': InputKind.LIMIT, 'Y limit': InputKind.LIMIT,
                             'E-stop': InputKind.ESTOP}
        if situation.has_probe:
            self._pressed['Probe'] = False
            self._input_kinds['Probe'] = InputKind.PROBE

        self._mpos = dict(HOME if situation.homed else START, a=0.0)
        self._offset = {axis.name: self._mpos[axis.name] if situation.work_zero_set else 0.0
                        for axis in self._axes}
        self._state = State.READY
        self._activity = Activity.NONE
        self._problem: Optional[Problem] = None
        self._homed = situation.homed
        self._trusted = situation.homed
        self._axis_homed = {name: situation.homed for name in HOME}
        self._zero_set = {axis.name: situation.work_zero_set for axis in self._axes}
        self._spindle_on = False
        self._rpm = 0.0
        self._feed_override = 100
        self._spindle_override = 100
        self._puck: Optional[float] = None  # the machine Z of its top, when it is there
        self._queue: Deque[_Step] = deque()
        self._run: Optional[_Run] = None
        self._held: Optional[Tuple[State, Activity]] = None  # what a pause interrupted
        self._quiet = False          # homing: nothing is reported
        self._homing_fails = False
        self._fail_next: Dict[str, Optional[str]] = {}
        self._fail_line: Optional[int] = None

        self._settings = {
            'steps_x': ('X steps', 'steps/inch', '8128'),
            'steps_y': ('Y steps', 'steps/inch', '8128'),
            'steps_z': ('Z steps', 'steps/inch', '10160'),
            'homing': ('Homing', None, 'on' if situation.can_home else 'off'),
        }
        self._known_good = {key: value[2] for key, value in self._settings.items()}
        self._log: Deque[str] = deque(maxlen=LOG_LINES)

        if situation.moving:
            target = dict(self._mpos, x=self._mpos['x'] + 10.0)
            self._queue.append(self._line_to(self._mpos, target, CAREFUL_SPEED))
            self._state, self._activity = State.MOVING, Activity.MOVING

        self._last = self._clock.now()
        self._published = self._snapshot()

    # --- Reading ---

    def status(self) -> MachineStatus:
        with self._session():
            pass
        return self._published

    def subscribe(self, listener: StatusListener) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)
        return unsubscribe

    def start(self) -> 'FakeMachine':
        """Keep listeners told as time passes (for a real clock)."""
        if self._ticker is None:
            self._ticker = threading.Thread(target=self._keep_time, daemon=True)
            self._ticker.start()
        return self

    def close(self) -> None:
        self._closing.set()
        if self._ticker is not None:
            self._ticker.join(timeout=1)
            self._ticker = None

    def _keep_time(self) -> None:
        every = max(0.001, 0.1 / getattr(self._clock, 'speed', 1.0))  # 0.1 s of its time
        while not self._closing.wait(every):
            with self._session():
                pass

    # --- Actions ---

    def stop(self) -> None:
        with self._accepted(Action.STOP):
            was_homing = self._activity == Activity.HOMING
            self._queue.clear()
            self._spindle(0)
            self._held = None
            self._quiet = False
            self._end_run(ProgramOutcome.STOPPED)
            if was_homing:
                self._lose_position()
                self._alarm(problem(ProblemKind.HOMING_FAILED,
                                    'Homing was stopped before it finished',
                                    raw='fake: homing stopped'))
            elif self._state != State.ALARM:
                self._state, self._activity = State.READY, Activity.NONE

    def pause(self) -> None:
        with self._accepted(Action.PAUSE):
            self._held = (self._state, self._activity)
            self._state = State.PAUSED

    def resume(self) -> None:
        with self._accepted(Action.RESUME):
            self._state, self._activity = self._held
            self._held = None

    def unlock(self) -> None:
        with self._accepted(Action.UNLOCK):
            self._state, self._activity, self._problem = State.READY, Activity.NONE, None

    def home(self, axis: Optional[str] = None) -> None:
        with self._accepted(Action.HOME, HomeRequest(axis=axis)) as failed:
            names = [axis.lower()] if axis else list(HOMING_ORDER)
            if any(name not in HOME for name in names):
                if self._state == State.READY:
                    self._problem = problem(ProblemKind.REFUSED,
                                            f'The {names[0]} axis has no home switch',
                                            raw='fake: no switch on that axis')
                return
            self._problem = None
            self._homing_fails = failed is not None
            at = dict(self._mpos)
            for name in names:
                target = dict(at, **{name: HOME[name]})
                step = self._line_to(at, target, HOMING_SPEED)
                step.duration = max(step.duration, 0.5)
                step.homes = name
                self._queue.append(step)
                at = target
            self._state, self._activity = State.MOVING, Activity.HOMING
            self._quiet = True

    def jog(self, axis: str, distance: float, speed: float) -> None:
        request = JogRequest(axis=axis, distance=distance, speed=speed)
        with self._accepted(Action.JOG, request) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            name = axis.lower()
            at = self._queue_end()
            target = dict(at, **{name: at[name] + distance})
            if not self._on_table(target):
                self._problem = problem(ProblemKind.OFF_TABLE, raw='fake: jog past travel')
                return
            feed = rules.jog_speed(self._snapshot(), request, self._policy)
            self._queue.append(self._line_to(at, target, feed))
            self._state, self._activity = State.MOVING, Activity.JOGGING

    def jog_cancel(self) -> None:
        with self._session():
            if self._state == State.MOVING and self._activity == Activity.JOGGING:
                self._queue.clear()
                self._state, self._activity = State.READY, Activity.NONE

    def set_work_zero(self, axes: List[str]) -> None:
        with self._accepted(Action.SET_WORK_ZERO, WorkZeroRequest(axes=list(axes))) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            self._zero_at({name: self._mpos[name.lower()] for name in axes})

    def set_work_zero_at(self, position: Dict[str, float]) -> None:
        request = WorkZeroAtRequest(position=dict(position))
        with self._accepted(Action.SET_WORK_ZERO_AT, request) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            self._zero_at(request.position)

    def _zero_at(self, position: Dict[str, float]) -> None:
        for name, value in position.items():
            self._offset[name.lower()] = value
            self._zero_set[name.lower()] = True

    def raise_z(self) -> None:
        with self._accepted(Action.RAISE_Z) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            target = dict(self._mpos, z=TRAVEL['z'][1])
            self._queue.append(self._line_to(self._mpos, target, TOP_SPEED['z']))
            self._state, self._activity = State.MOVING, Activity.MOVING

    def go_to(self, x: float, y: float) -> None:
        with self._accepted(Action.GO_TO, GoToRequest(x=x, y=y)) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            top = dict(self._mpos, z=TRAVEL['z'][1])
            self._queue.append(self._line_to(self._mpos, top, TOP_SPEED['z']))
            self._queue.append(self._line_to(top, dict(top, x=x, y=y), TOP_SPEED['x']))
            self._state, self._activity = State.MOVING, Activity.MOVING

    def probe_z_zero(self, height: float, max_travel: float) -> None:
        request = ProbeRequest(height=height, max_travel=max_travel)
        with self._accepted(Action.PROBE_Z_ZERO, request) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            start = self._mpos['z']
            floor = rules.probe_floor(self._snapshot(), max_travel)
            at = dict(self._mpos)

            def move(z: float, speed: float, then: Optional[Callable[[], None]] = None) -> None:
                nonlocal at
                target = dict(at, z=z)
                step = self._line_to(at, target, speed)
                step.then = then
                self._queue.append(step)
                at = target

            def nothing_there() -> None:
                self._problem = probe_no_touch(start - floor, raw='fake: no touch')

            between, clear = PROBE_LIFTS
            if self._puck is None or self._puck < floor:
                move(floor, PROBE_SPEEDS[0], then=nothing_there)
                move(start, TOP_SPEED['z'])
            else:
                touch = self._puck
                move(touch, PROBE_SPEEDS[0])
                move(min(touch + between, TRAVEL['z'][1]), TOP_SPEED['z'])
                move(touch, PROBE_SPEEDS[1], then=lambda: self._zero_at({'z': touch - height}))
                move(min(touch + clear, TRAVEL['z'][1]), TOP_SPEED['z'])
            self._state, self._activity = State.MOVING, Activity.MOVING

    def spindle_on(self, rpm: float) -> None:
        with self._accepted(Action.SPINDLE_ON, SpindleRequest(rpm=rpm)) as failed:
            if failed is not None:
                self._refuse(failed)
                return
            self._spindle(rpm)

    def spindle_off(self) -> None:
        with self._accepted(Action.SPINDLE_OFF):
            self._spindle(0)

    def set_override(self, kind: OverrideKind, percent: int) -> None:
        with self._accepted(Action.SET_OVERRIDE, OverrideRequest(kind=kind, percent=percent)):
            if OverrideKind(kind) == OverrideKind.FEED:
                self._feed_override = percent
            else:
                self._spindle_override = percent

    def check_program(self, program: Program) -> None:
        with self._accepted(Action.CHECK_PROGRAM, program):
            self._begin(program, is_check=True)

    def run_program(self, program: Program) -> None:
        program = checked(program, self.status())  # the checks before a cut
        with self._accepted(Action.RUN_PROGRAM, program):
            self._begin(program, is_check=False)

    # --- The board passage ---

    def read_settings(self) -> List[BoardSetting]:
        with self._accepted(Action.READ_SETTINGS):
            return [BoardSetting(id=key, name=name, unit=unit, value=value,
                                 differs=value != self._known_good.get(key))
                    for key, (name, unit, value) in self._settings.items()]

    def save_settings(self) -> None:
        with self._accepted(Action.SAVE_SETTINGS):
            self._known_good = {key: value[2] for key, value in self._settings.items()}

    def send_raw(self, line: str) -> List[str]:
        with self._accepted(Action.SEND_RAW, RawRequest(line=line)):
            key, equals, value = line.partition('=')
            if equals and key.strip() in self._settings:
                name, unit, _ = self._settings[key.strip()]
                self._settings[key.strip()] = (name, unit, value.strip())
                reply = ['ok']
            else:
                reply = [f'fake: {line}']
            self._log.extend(f'< {text}' for text in reply)
            return reply

    def board_log(self) -> List[str]:
        with self._lock:
            return list(self._log)

    # --- The rig ---

    def press(self, input_name: str) -> None:
        with self._session():
            name = self._input_name(input_name)
            self._pressed[name] = True
            self._log.append(f'! pressed {name}')
            if self._state == State.DISCONNECTED:
                return
            kind = self._input_kinds[name]
            if kind == InputKind.ESTOP:
                self._hard_stop(problem(ProblemKind.ESTOP, raw='fake: e-stop'))
            elif kind == InputKind.LIMIT and self._activity != Activity.HOMING:
                self._hard_stop(problem(ProblemKind.LIMIT, raw=f'fake: {name}'))

    def release(self, input_name: str) -> None:
        with self._session():
            name = self._input_name(input_name)
            self._pressed[name] = False
            self._log.append(f'! released {name}')

    def place_puck(self, top: Optional[float]) -> None:
        with self._session():
            self._puck = top
            self._log.append('! puck taken away' if top is None else f'! puck at z {top:g}')

    def drop_link(self) -> None:
        with self._session():
            self._log.append('! link dropped')
            self._queue.clear()
            self._held = None
            self._quiet = False
            self._spindle(0)
            self._end_run(ProgramOutcome.FAILED)
            self._lose_position()
            self._state, self._activity = State.DISCONNECTED, Activity.NONE
            self._problem = problem(ProblemKind.LINK_LOST, raw='fake: link dropped')

    def restore_link(self) -> None:
        with self._session():
            if self._state != State.DISCONNECTED:
                return
            self._log.append('! link restored')
            self._homed = False
            self._state, self._activity, self._problem = State.READY, Activity.NONE, None
            if self._pressed['E-stop']:
                self._alarm(problem(ProblemKind.ESTOP, raw='fake: e-stop'))

    def fail_next(self, action: str, sentence: Optional[str] = None) -> None:
        with self._lock:
            self._fail_next[Action(action).value] = sentence

    def fail_program_at(self, line: int) -> None:
        with self._lock:
            self._fail_line = line

    def advance(self, seconds: float) -> None:
        if not isinstance(self._clock, ManualClock):
            time.sleep(seconds / self._clock.speed)
            return
        remaining = seconds
        while remaining > 1e-9:
            step = min(TICK, remaining)
            self._clock.move(step)
            remaining -= step
            with self._session():
                pass

    # --- Sessions: every way in takes the lock, lets time pass, and reports changes ---

    @contextmanager
    def _session(self):
        changed, listeners = None, []
        try:
            with self._lock:
                try:
                    self._tick()
                    yield
                finally:
                    changed = self._collect()
                    listeners = list(self._listeners)
        finally:
            if changed is not None:
                for listener in listeners:
                    listener(changed)

    @contextmanager
    def _accepted(self, action: Action, request=None):
        """Ask the rules, then let the action happen. Yields the sentence the rig
        has set this action to fail with, or None."""
        with self._session():
            rules.require(self._snapshot(), action, request, self._policy)
            self._log.append(f'> {action.value}'
                             + (f' {request.model_dump()}' if request is not None
                                and not isinstance(request, Program) else ''))
            if self._state == State.READY:
                self._problem = None
            failed = None
            if action.value in self._fail_next:
                failed = self._fail_next.pop(action.value) or ''
            yield failed

    def _refuse(self, sentence: str) -> None:
        self._problem = problem(ProblemKind.REFUSED, sentence or None,
                                raw='fake: rigged to fail')

    def _collect(self) -> Optional[MachineStatus]:
        """The new status, if it is worth telling anyone."""
        if self._quiet and self._published.activity == Activity.HOMING:
            return None  # homing was reported once; nothing more until it ends
        snapshot = self._snapshot()
        same = snapshot.model_copy(update={'as_of': self._published.as_of})
        if same == self._published:
            return None
        self._published = snapshot
        return snapshot

    def _snapshot(self) -> MachineStatus:
        moving = self._queue and self._state in (State.MOVING, State.RUNNING)
        feed = self._queue[0].feed * self._scale(self._queue[0]) if moving else 0.0
        status = MachineStatus(
            state=self._state, activity=self._activity, problem=self._problem,
            axes=self._axes,
            position={name: round(value - self._offset[name], 4)
                      for name, value in self._mpos.items()},
            machine_position={name: round(value, 4) for name, value in self._mpos.items()},
            homed=self._homed, position_trusted=self._trusted,
            work_zero_set=dict(self._zero_set),
            inputs=[MachineInput(name=name, kind=self._input_kinds[name],
                                 active=pressed or self._switch_closed(name)
                                 or self._touching(name))
                    for name, pressed in self._pressed.items()],
            spindle=Spindle(on=self._spindle_on, rpm=self._rpm),
            feed=round(feed, 2),
            overrides=Overrides(feed=self._feed_override, spindle=self._spindle_override),
            program=self._progress(),
            capabilities=self._capabilities,
            board=BoardInfo(identity='GPRO fake machine', kind=MachineKind.FAKE),
            as_of=self._clock.wall(),
        )
        return status.model_copy(
            update={'actions': rules.availability(status, self._policy)})

    def _progress(self) -> Optional[ProgramProgress]:
        run = self._run
        if run is None:
            return None
        return ProgramProgress(
            name=run.program.name, total_lines=len(run.lines), line_reached=run.reached,
            is_check=run.is_check, started_at=run.started_at, outcome=run.outcome)

    # --- Time passing ---

    def _tick(self) -> None:
        now = self._clock.now()
        remaining = now - self._last
        self._last = now
        if remaining <= 0 or self._state not in (State.MOVING, State.RUNNING):
            return
        if self._activity == Activity.CHECKING:
            self._check_lines(remaining)
            return
        self._take_in()
        while remaining > 1e-9 and self._queue:
            step = self._queue[0]
            if step.start is None:
                step.start = dict(self._mpos)
                if step.spindle is not None:
                    self._spindle(step.spindle)
                if step.line:
                    self._run.reached = step.line
            scale = self._scale(step)
            used = min(step.duration - step.elapsed, remaining * scale)
            step.elapsed += used
            remaining -= used / scale
            done = step.elapsed >= step.duration - 1e-9
            if step.target is not None and not self._place(step, 1.0 if done
                                                           else step.elapsed / step.duration):
                return
            if done:
                self._queue.popleft()
                if step.homes:
                    self._axis_homed[step.homes] = True
                if step.then:
                    step.then()
                self._take_in()
        if not self._queue and self._state in (State.MOVING, State.RUNNING):
            self._drained()

    def _scale(self, step: _Step) -> float:
        """How fast time runs for this step: the feed override, for program moves."""
        if step.line and step.target is not None:
            return self._feed_override / 100.0
        return 1.0

    def _place(self, step: _Step, fraction: float) -> bool:
        """Put the machine where this step has got to. False if it ran onto a switch."""
        position = {name: start + (step.target[name] - start) * fraction
                    for name, start in step.start.items()}
        if step.arc is not None:
            cx, cy, radius, angle, sweep = step.arc
            position['x'] = cx + radius * math.cos(angle + sweep * fraction)
            position['y'] = cy + radius * math.sin(angle + sweep * fraction)
        hit = None
        if step.homes is None:
            for name, (low, high) in TRAVEL.items():
                low, high = low - SWITCH_PAST_TRAVEL, high + SWITCH_PAST_TRAVEL
                if not low <= position[name] <= high:
                    position[name] = min(max(position[name], low), high)
                    hit = name
        self._mpos = position
        if hit:
            self._hard_stop(problem(ProblemKind.LIMIT, raw=f'fake: {SWITCH_INPUT[hit]}'))
        return hit is None

    def _drained(self) -> None:
        """The last thing queued has been done."""
        if self._activity == Activity.HOMING:
            self._quiet = False
            if self._homing_fails:
                self._homing_fails = False
                self._lose_position()
                self._alarm(problem(ProblemKind.HOMING_FAILED, raw='fake: no switch found'))
                return
            if all(self._axis_homed.values()):
                self._homed = self._trusted = True
        elif self._state == State.RUNNING:
            run = self._run
            if not (run.ended or run.taken >= len(run.lines)):
                return
            run.outcome = ProgramOutcome.FINISHED
        self._state, self._activity = State.READY, Activity.NONE

    # --- Programs ---

    def _begin(self, program: Program, is_check: bool) -> None:
        self._run = _Run(program=program, is_check=is_check, started_at=self._clock.wall(),
                         lines=program.gcode.splitlines(), fail_at=self._fail_line,
                         rpm=self._rpm, spindle_on=self._spindle_on,
                         planned=dict(self._mpos))
        self._fail_line = None
        self._state = State.RUNNING
        self._activity = Activity.CHECKING if is_check else Activity.RUNNING

    def _take_in(self) -> None:
        """Read program lines into the queue, some way ahead of the tool."""
        run = self._run
        if self._state != State.RUNNING or run is None or run.is_check:
            return
        while len(self._queue) < LINES_AHEAD and not run.ended and run.taken < len(run.lines):
            if not self._read_next(run):
                return

    def _check_lines(self, seconds: float) -> None:
        run = self._run
        for _ in range(max(1, int(seconds * CHECK_LINES_A_SECOND))):
            if run.ended or run.taken >= len(run.lines):
                run.outcome = ProgramOutcome.FINISHED
                self._state, self._activity = State.READY, Activity.NONE
                return
            if not self._read_next(run):
                return
            run.reached = run.taken

    def _read_next(self, run: _Run) -> bool:
        """Take in one line. False if that ended the program badly."""
        number = run.taken + 1
        text = run.lines[run.taken]
        try:
            if run.fail_at == number:
                raise _LineRefused()
            step = self._read_line(run, text, number)
        except _LineRefused:
            self._fail_run(problem(
                ProblemKind.PROGRAM_ERROR,
                f'The machine refused line {number} of the program',
                raw=f'fake: refused "{text.strip()}"', line=number, line_text=text.strip()))
            return False
        except _OffTable:
            self._fail_run(None)
            self._alarm(problem(
                ProblemKind.OFF_TABLE,
                f'Line {number} of the program would go past the edge of the table',
                raw=f'fake: off table "{text.strip()}"', line=number, line_text=text.strip()))
            return False
        run.taken = number
        if not run.is_check:
            self._queue.append(step)
        return True

    def _fail_run(self, why: Optional[Problem]) -> None:
        """A program that does not finish leaves the spindle off and nothing moving."""
        self._queue.clear()
        self._spindle(0)
        self._held = None
        self._end_run(ProgramOutcome.FAILED)
        self._state, self._activity, self._problem = State.READY, Activity.NONE, why

    def _end_run(self, outcome: ProgramOutcome) -> None:
        if self._run is not None and self._run.outcome == ProgramOutcome.RUNNING:
            self._run.outcome = outcome

    def _read_line(self, run: _Run, text: str, number: int) -> _Step:
        """One line of G-code as a step. Lenient: words it does not know are passed
        over. It is a stand-in for a controller, not a check of the program."""
        code = _COMMENT.sub('', text).strip().upper()
        step = _Step(line=number)
        if not code or code == '%':
            return step
        if _WORD.sub('', code).strip():
            raise _LineRefused()
        words: Dict[str, List[float]] = {}
        for letter, value in _WORD.findall(code):
            words.setdefault(letter, []).append(float(value))

        dwell = machine_coordinates = False
        for g in words.get('G', []):
            if g in (0, 1, 2, 3):
                run.motion = int(g)
            elif g == 4:
                dwell = True
            elif g in (20, 21):
                run.inches = g == 20
            elif g in (90, 91):
                run.absolute = g == 90
            elif g == 53:
                machine_coordinates = True
        if 'F' in words:
            run.feed = self._length(run, words['F'][-1])
        if 'S' in words:
            run.rpm = words['S'][-1]
            if run.spindle_on:
                step.spindle = run.rpm
        for m in words.get('M', []):
            if m in (3, 4):
                step.spindle = run.rpm
            elif m == 5:
                step.spindle = 0
            elif m in (2, 30):
                run.ended = True
        if step.spindle is not None:
            run.spindle_on = step.spindle > 0

        if dwell:
            step.duration = words.get('P', [0.0])[-1]  # seconds
            return step
        # An arc with I or J and no axis word is a full circle, back to where it
        # starts (as grblHAL's own firmware cut it on a desk)
        full_circle = run.motion in (2, 3) and ('I' in words or 'J' in words)
        if not any(axis in words for axis in 'XYZA') and not full_circle:
            return step

        start = run.planned
        target = dict(start)
        for name in ('x', 'y', 'z', 'a'):
            if name.upper() not in words:
                continue
            value = words[name.upper()][-1]
            if name != 'a':
                value = self._length(run, value)
            if machine_coordinates:
                target[name] = value
            elif run.absolute:
                target[name] = value + self._offset[name]
            else:
                target[name] = start[name] + value
        if not run.is_check and not self._on_table(target):
            raise _OffTable()

        if run.motion == 0:
            moved = self._line_to(start, target, min(TOP_SPEED.values()))
        else:
            if not run.feed:
                raise _LineRefused()
            moved = self._line_to(start, target, run.feed)
            if run.motion in (2, 3):
                self._bend(run, moved, start, target, words)
        step.target, step.arc = moved.target, moved.arc
        step.feed, step.duration = moved.feed, moved.duration
        run.planned = target
        return step

    def _bend(self, run: _Run, step: _Step, start, target, words) -> None:
        """Turn a straight step into an arc about the centre given by I and J."""
        if 'R' in words or not ('I' in words or 'J' in words):
            raise _LineRefused()  # this stand-in reads arcs with I and J only
        cx = start['x'] + self._length(run, words.get('I', [0.0])[-1])
        cy = start['y'] + self._length(run, words.get('J', [0.0])[-1])
        radius = math.hypot(start['x'] - cx, start['y'] - cy)
        if abs(math.hypot(target['x'] - cx, target['y'] - cy) - radius) > ARC_TOLERANCE:
            raise _LineRefused()  # the end is not on the circle
        begin = math.atan2(start['y'] - cy, start['x'] - cx)
        end = math.atan2(target['y'] - cy, target['x'] - cx)
        sweep = end - begin
        clockwise = run.motion == 2
        if clockwise and sweep >= -1e-9:
            sweep -= 2 * math.pi
        elif not clockwise and sweep <= 1e-9:
            sweep += 2 * math.pi
        length = math.hypot(radius * sweep, target['z'] - start['z'])
        step.arc = (cx, cy, radius, begin, sweep)
        step.duration = length / step.feed * 60.0

    @staticmethod
    def _length(run: _Run, value: float) -> float:
        return value if run.inches else mm_to_inches(value)

    # --- Helpers ---

    @staticmethod
    def _line_to(start: Dict[str, float], target: Dict[str, float], feed: float) -> _Step:
        distance = math.sqrt(sum((target[name] - start[name]) ** 2 for name in 'xyz'))
        if distance == 0:
            distance = abs(target['a'] - start['a'])
        return _Step(target=dict(target), feed=feed, duration=distance / feed * 60.0)

    def _queue_end(self) -> Dict[str, float]:
        """Where the machine will be when everything queued is done."""
        for step in reversed(self._queue):
            if step.target is not None:
                return dict(step.target)
        return dict(self._mpos)

    def _on_table(self, target: Dict[str, float]) -> bool:
        """The machine guards the edges of the table only once it knows where it is."""
        if not (self._homed and self._trusted):
            return True
        return rules.past_edge(self._capabilities.table, target) is None

    def _touching(self, input_name: str) -> bool:
        return (self._input_kinds[input_name] == InputKind.PROBE and self._puck is not None
                and self._mpos['z'] <= self._puck + 1e-9)

    def _switch_closed(self, input_name: str) -> bool:
        for name, (low, high) in TRAVEL.items():
            if SWITCH_INPUT[name] != input_name:
                continue
            if not (low - SWITCH_PAST_TRAVEL + 1e-9 < self._mpos[name]
                    < high + SWITCH_PAST_TRAVEL - 1e-9):
                return True
        return False

    def _input_name(self, given: str) -> str:
        for name in self._pressed:
            if name.lower() == given.lower():
                return name
        raise KeyError(f'This machine has no input called {given}')

    def _spindle(self, rpm: float) -> None:
        self._spindle_on = rpm > 0
        self._rpm = float(rpm)

    def _lose_position(self) -> None:
        self._trusted = False
        self._axis_homed = {name: False for name in HOME}
        self._zero_set = {name: False for name in self._zero_set}

    def _alarm(self, why: Problem) -> None:
        self._state, self._activity, self._problem = State.ALARM, Activity.NONE, why

    def _hard_stop(self, why: Problem) -> None:
        """An E-stop or a limit switch: everything halts at once."""
        self._queue.clear()
        self._held = None
        self._quiet = False
        self._homing_fails = False
        self._spindle(0)
        self._end_run(ProgramOutcome.FAILED)
        self._lose_position()
        self._alarm(why)
