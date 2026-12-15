"""Who is driving, and holding a jog button.

Two rules of the local API that are about pages, not about the machine:

- **One driver at a time.** Several tabs may be open on the CNC screen. The
  first to act holds control; the others watch, and one of them drives only
  after taking control on purpose.
- **Holding a jog button is a run of short jogs, kept alive by a heartbeat.**
  The page says "still held" several times a second. While it does, the
  machine is kept a short distance ahead; when it stops saying so, the jog is
  cancelled. The heartbeat covers the page dying. The short jogs cover this
  process dying, when nothing is left to cancel anything and the board would
  finish whatever it had been given.

Imports: the contract and the op core.
"""
from dataclasses import dataclass
import threading
import time
from typing import Callable, Optional

from machine.contract import Activity, AxisKind, Machine, MachineError, MachineStatus, State
from opcore import OpConflict, OpDenied

# A held jog ends when no heartbeat has come for this long.
HEARTBEAT_SECONDS = 0.25
# How often a held jog is looked at, to top it up or to end it.
TICK_SECONDS = 0.02
# A rotary axis has no "short distance" in inches: it is kept this far ahead in time.
ROTARY_LEAD_SECONDS = 0.25

NOT_THE_DRIVER = ('Another tab is controlling the machine. Take control to use this one')
NO_CLIENT = 'This page did not say which tab it is'


class Control:
    """One driver at a time. A driver is a page, named by an id of its own making."""

    def __init__(self, changed: Callable[[], None] = lambda: None):
        self._lock = threading.Lock()
        self._driver: Optional[str] = None
        self._changed = changed

    @property
    def driver(self) -> Optional[str]:
        return self._driver

    def require(self, client: Optional[str]) -> None:
        """This page is about to act on the machine. The first to do so becomes
        the driver; anyone else is refused."""
        if not client:
            raise OpDenied(NO_CLIENT)
        with self._lock:
            if self._driver == client:
                return
            if self._driver is not None:
                raise OpConflict(NOT_THE_DRIVER)
            self._driver = client
        self._changed()

    def take(self, client: Optional[str]) -> None:
        """Become the driver, whoever was."""
        if not client:
            raise OpDenied(NO_CLIENT)
        self._set(client, only_from=None)

    def release(self, client: Optional[str]) -> None:
        """Stop being the driver. Nothing happens if this page was not."""
        self._set(None, only_from=client)

    def _set(self, driver: Optional[str], only_from: Optional[str]) -> None:
        with self._lock:
            if only_from is not None and self._driver != only_from:
                return
            if self._driver == driver:
                return
            self._driver = driver
        self._changed()


@dataclass
class _Hold:
    client: str
    axis: str
    direction: int            # +1 or -1
    speed: float
    last_beat: float
    target: Optional[float] = None  # how far the machine has been told to go
    blocked: bool = False     # the machine would not go further: wait for a release


class JogHold:
    """A jog button being held: a run of short jogs, for as long as heartbeats
    arrive."""

    def __init__(self, machine: Machine, clock: Callable[[], float] = time.monotonic,
                 heartbeat_seconds: float = HEARTBEAT_SECONDS):
        self._machine = machine
        self._clock = clock
        self._heartbeat_seconds = heartbeat_seconds
        self._lock = threading.RLock()
        self._hold: Optional[_Hold] = None
        self._closing = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # --- From the page ---

    def beat(self, client: str, axis: str, direction: int, speed: float) -> None:
        """The button is held (still). The first beat starts the jog and raises
        what the machine raises if it refuses; each later one keeps it alive."""
        axis = axis.lower()
        with self._lock:
            hold = self._hold
            same = (hold is not None
                    and (hold.client, hold.axis, hold.direction) == (client, axis, direction))
            if same:
                hold.last_beat = self._clock()
                hold.speed = speed
                return
            if hold is not None:
                self._end()
            self._hold = _Hold(client=client, axis=axis, direction=direction, speed=speed,
                               last_beat=self._clock())
            try:
                self._top_up()
            except MachineError:
                self._hold = None
                raise

    def release(self, client: Optional[str] = None) -> None:
        """The button was let go. With a client, only that page's hold ends."""
        with self._lock:
            if self._hold is None or (client is not None and self._hold.client != client):
                return
            self._end()

    @property
    def holding(self) -> bool:
        return self._hold is not None

    # --- Keeping it going ---

    def tick(self) -> None:
        """Top the jog up while heartbeats arrive; end it when they stop."""
        with self._lock:
            hold = self._hold
            if hold is None:
                return
            if self._clock() - hold.last_beat > self._heartbeat_seconds:
                self._end()
                return
            try:
                self._top_up()
            except MachineError:
                # The status says why. Nothing more is asked for until a release.
                hold.blocked = True

    def start(self) -> 'JogHold':
        if self._thread is None:
            self._thread = threading.Thread(target=self._keep, name='jog-hold', daemon=True)
            self._thread.start()
        return self

    def close(self) -> None:
        self._closing.set()
        self.release()
        if self._thread is not None:
            self._thread.join(timeout=1.0)

    def _keep(self) -> None:
        while not self._closing.wait(TICK_SECONDS):
            self.tick()

    def _end(self) -> None:
        self._hold = None
        try:
            self._machine.jog_cancel()
        except MachineError:
            pass  # Not connected: there is nothing to cancel that we could reach

    def _top_up(self) -> None:
        """Ask for as much more as keeps the machine one step ahead, never more."""
        hold = self._hold
        if hold.blocked:
            return
        status = self._machine.status()
        jogging = status.state == State.MOVING and status.activity == Activity.JOGGING
        if hold.target is not None and not jogging and status.state != State.READY:
            hold.blocked = True  # an alarm, a lost link: the status says what
            return
        position = status.position[hold.axis] if hold.axis in status.position else None
        if position is None:
            # An axis the machine does not have: let the machine say so
            self._machine.jog(hold.axis, hold.direction * 1.0, hold.speed)
            return
        if hold.target is None:
            hold.target = position
        step = self._step(status, hold)
        lead = (hold.target - position) * hold.direction
        more = step - lead
        if more < step * 0.1:
            return
        before = status.problem
        self._machine.jog(hold.axis, hold.direction * more, hold.speed)
        hold.target += hold.direction * more
        after = self._machine.status().problem
        if after is not None and after != before:
            hold.blocked = True  # the edge of the table, or the board said no

    @staticmethod
    def _step(status: MachineStatus, hold: _Hold) -> float:
        """The furthest ahead the machine is ever kept: the most it can travel
        after this process dies."""
        axis = status.axis(hold.axis)
        if axis is not None and axis.kind == AxisKind.ROTARY:
            top = status.capabilities.top_speed.get(hold.axis) or hold.speed
            return min(hold.speed, top) / 60.0 * ROTARY_LEAD_SECONDS
        return status.capabilities.held_jog_step
