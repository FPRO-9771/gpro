"""``GrblMachine``: the contract's ``Machine`` for a grblHAL board.

From above it is the same machine as the fake. Underneath:

- Every action asks ``machine/rules.py`` first, on the status as it is now. The
  mapper refuses nothing on its own judgment. If the board then refuses what the
  rules allowed, that becomes a ``problem`` in the status.
- What the board says is folded into the status by ``StatusFolder``
  (``status.py``); this file does the sending, and owns the threads.
- A dropped connection is a state. ``start()`` begins a thread that finds the
  board, and finds it again whenever it is lost.

Threads, and the two locks that keep them apart:

- the link's reader calls ``_on_record`` for each line from the board;
- the keeper connects, reconnects, and reads the board's facts when it is still;
- a job (a homing, or a program) has a thread of its own, since its replies
  come only when the motion is over;
- actions are called from whatever thread the GPRO half uses.

``_lock`` guards what is known (the folder, the published status) and is never
held while waiting for the board: the reader needs it to deliver the very reply
being waited for. ``_doing`` lets one action talk to the board at a time. Stop,
pause and the other real-time bytes wait for neither.

**Listeners are called on whichever thread changed the status, often the reader.
A listener must return quickly and must not call an action.**
"""
from contextlib import contextmanager
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, TextIO

from machine import rules
from machine.contract import (
    Action, BoardSetting, GoToRequest, HomeRequest, JogRequest, Machine, MachineKind,
    MachineStatus, OverrideKind, OverrideRequest, ProbeRequest, Problem, ProblemKind,
    Program, ProgramOutcome, RawRequest, SpindleRequest, State, StatusListener,
    WorkZeroAtRequest, WorkZeroRequest, probe_no_touch, problem,
)
from machine.grbl import protocol
from machine.grbl.errors import (
    AbandonedError, AlarmError, CommandError, MachineError as BoardError, NoReplyError,
    NotConnectedError as LinkDown, TransportError,
)
from machine.grbl.link import Link
from machine.grbl.protocol import Record, Welcome
from machine.grbl.transport import Transport
from machine.mapper import board
from machine.mapper.profile import OMIO_PICOBOB, Profile
from machine.mapper.run import Job, ProgramRun, override_bytes
from machine.mapper.status import ALARM, CHECK, HOLD, IDLE, RUN, STILL, StatusFolder
from machine.precut import checked
from machine.rules import Policy
from src.utils.units import inches_to_mm

POLL_SECONDS = 0.1          # how often the board is asked for its status
RETRY_SECONDS = 1.0         # between tries at finding the board
COMMAND_SECONDS = 5.0       # for the reply to an ordinary line
FRESH_SECONDS = 0.5         # for a status report that was asked for
HOMING_SECONDS = 180.0      # for one homing command: its ok comes when homing ends
STOP_SECONDS = 3.0          # for the machine to come to rest; then it is reset
RESTART_SECONDS = 3.0       # for the welcome line after a reset
JOB_STOP_SECONDS = 15.0     # for a stopped job to finish tidying up
IDENTIFY_TRIES = 3

NOT_STOPPED = ('GPRO could not confirm that the machine has stopped and the spindle is '
               'off. Use the E-stop')
NO_ANSWER = 'The machine did not answer'

TransportFactory = Callable[[], Transport]


class GrblMachine(Machine):

    def __init__(self, open_transport: TransportFactory, profile: Profile = OMIO_PICOBOB,
                 policy: Policy = Policy(), kind: MachineKind = MachineKind.REAL,
                 poll_seconds: float = POLL_SECONDS, retry_seconds: float = RETRY_SECONDS,
                 known_good: Optional[Path] = None, traffic_log: Optional[TextIO] = None):
        """``open_transport`` makes the connection to try, each time one is
        needed; it may raise ``TransportError`` (no board found)."""
        self._open_transport = open_transport
        self._profile = profile
        self._policy = policy
        self._poll_seconds = poll_seconds
        self._retry_seconds = retry_seconds
        self._traffic_log = traffic_log

        self._lock = threading.RLock()
        self._heard = threading.Condition(self._lock)   # told whenever anything changes
        self._doing = threading.Lock()
        self._fold = StatusFolder(profile, policy, kind)
        self._published = self._fold.status()
        self._listeners: List[StatusListener] = []

        self._link: Optional[Link] = None
        self._job: Optional[Job] = None
        self._keeper: Optional[threading.Thread] = None
        self._closing = threading.Event()
        self._wake = threading.Event()          # the keeper has something to do
        self._welcomed = threading.Event()      # the board said its welcome line
        self._identified = False
        self._identify_tries = 0

        self._traffic = board.Traffic()
        self._known_good = board.KnownGood(known_good)
        self._settings: dict = {}
        self._details: dict = {}
        self._raw: Optional[List[str]] = None   # collecting the replies to a raw line

    # --- Life cycle ---

    def start(self) -> 'GrblMachine':
        """Begin looking for the board, and keep the connection from then on."""
        if self._keeper is None:
            self._keeper = threading.Thread(target=self._keep, name='machine-keeper', daemon=True)
            self._keeper.start()
        return self

    def wait_until_connected(self, timeout: float = 5.0) -> bool:
        """Wait until the board has been heard from and, if it is still, read.
        For a command line or a test: the status says the same thing."""

        def ready() -> bool:
            if not self._fold.link_up:
                return False
            still = self._fold.board_state in (IDLE, ALARM) and self._job is None
            return self._identified or not still or self._identify_tries >= IDENTIFY_TRIES

        with self._lock:
            return self._heard.wait_for(ready, timeout)

    def close(self) -> None:
        self._closing.set()
        self._wake.set()
        link = self._link
        if link is not None:
            link.stop()
        if self._keeper is not None and self._keeper is not threading.current_thread():
            self._keeper.join(timeout=2.0)
        with self._lock:
            self._heard.notify_all()

    # --- Reading ---

    def status(self) -> MachineStatus:
        return self._published

    def subscribe(self, listener: StatusListener):
        with self._lock:
            self._listeners.append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)
        return unsubscribe

    def refresh(self, timeout: float = FRESH_SECONDS) -> MachineStatus:
        """Ask the board for its status now and wait for the answer, rather than
        for the next poll. While homing the board answers nothing: not asked."""
        with self._lock:
            quiet = self._fold.homing
        if not quiet:
            self.ask(timeout)
        return self._published

    # --- Actions ---

    def stop(self) -> None:
        self._accept(Action.STOP)
        with self._lock:
            job = self._job
            homing = self._fold.homing
            if job is not None:
                job.stopping = True     # from here no program line is sent
            self._heard.notify_all()
        # The stop byte slows to a stop and keeps the position. Homing is not
        # known to listen to it: a reset ends that.
        self._now(protocol.SOFT_RESET if homing else protocol.STOP)
        link = self._link
        if link is not None:
            link.abandon('Stop was pressed')
        if job is not None and job.thread is not threading.current_thread():
            job.thread.join(JOB_STOP_SECONDS)   # it brings the machine to rest
        else:
            with self._doing:
                self.come_to_rest(sent=True)
        self.refresh()

    def pause(self) -> None:
        self._accept(Action.PAUSE)
        with self._changing():
            # A hold is sent only to a board that says it is running: one sent to
            # an idle board would hold it for no reason anyone could see.
            running = self._fold.board_state == RUN
            if self._fold.run_live() or self._fold.sequence:
                self._fold.hold_asked = True
        if running:
            self._now(protocol.FEED_HOLD)
        self.refresh()

    def resume(self) -> None:
        self._accept(Action.RESUME)
        with self._changing():
            held = self._fold.board_state == HOLD
            self._fold.hold_asked = False
        if held:
            self._now(protocol.CYCLE_START)
        self.refresh()

    def unlock(self) -> None:
        with self._doing:
            self._accept(Action.UNLOCK)
            with self._lock:
                alarmed = self._fold.board_state == ALARM
            if not alarmed:
                self._restart()     # a state with no translation: a reset is the way out
            else:
                try:
                    self.send(protocol.UNLOCK)
                except CommandError:
                    # Some alarms want a reset before they can be unlocked
                    self._restart()
                    self._command(protocol.UNLOCK)
                except BoardError as error:
                    self._failed(error)
            self.refresh()

    def home(self, axis: Optional[str] = None) -> None:
        with self._doing:
            self._accept(Action.HOME, HomeRequest(axis=axis))
            if axis is not None:
                letters = [axis.upper()]
            elif self._profile.homes_one_axis_at_a_time:
                letters = list(self._profile.homing_order)
            else:
                letters = [None]
            with self._changing():
                self._fold.homing_started()
                self._begin_job(self._home, letters)

    def jog(self, axis: str, distance: float, speed: float) -> None:
        request = JogRequest(axis=axis, distance=distance, speed=speed)
        with self._doing:
            status = self._accept(Action.JOG, request)
            speed = rules.jog_speed(status, request, self._policy)
            letter = axis.upper()
            if letter not in self._profile.rotary:  # a rotary axis is in degrees
                distance, speed = inches_to_mm(distance), inches_to_mm(speed)
            self._command(protocol.jog(letter, distance, speed))
            self.refresh()

    def jog_cancel(self) -> None:
        with self._lock:
            connected = self._fold.link_up
        if connected:
            self._now(protocol.JOG_CANCEL)  # the board ignores it unless it is jogging
            self.refresh()

    def set_work_zero(self, axes: List[str]) -> None:
        with self._doing:
            self._accept(Action.SET_WORK_ZERO, WorkZeroRequest(axes=list(axes)))
            if self._command(protocol.set_work_zero([name.upper() for name in axes])):
                with self._changing():
                    self._fold.zero_set(list(axes))
            self.refresh()

    def set_work_zero_at(self, position: Dict[str, float]) -> None:
        request = WorkZeroAtRequest(position=dict(position))
        with self._doing:
            self._accept(Action.SET_WORK_ZERO_AT, request)
            if self._command(self._zero_at(request.position)):
                with self._changing():
                    self._fold.zero_set_at(request.position)
            self.refresh()

    def _zero_at(self, position: Dict[str, float]) -> str:
        rotary = self._profile.rotary.lower()
        return protocol.set_work_zero_at({
            name: value if name.lower() in rotary else inches_to_mm(value)
            for name, value in position.items()})

    def raise_z(self) -> None:
        with self._doing:
            self._accept(Action.RAISE_Z)
            self._command(protocol.machine_move({'z': self._top_mm()}))
            self.refresh()

    def _top_mm(self) -> float:
        """GUESS: after homing the top of Z is the pull-off distance below the
        switch, in machine coordinates."""
        with self._lock:
            return -self._fold.facts.pull_off_mm

    def go_to(self, x: float, y: float) -> None:
        request = GoToRequest(x=x, y=y)

        def lift_then_travel(send) -> None:
            send(protocol.machine_move({'z': self._top_mm()}))
            send(protocol.machine_move({'x': inches_to_mm(x), 'y': inches_to_mm(y)}))

        with self._doing:
            self._accept(Action.GO_TO, request)
            self._begin_sequence(lift_then_travel)

    def probe_z_zero(self, height: float, max_travel: float) -> None:
        request = ProbeRequest(height=height, max_travel=max_travel)
        with self._doing:
            status = self._accept(Action.PROBE_Z_ZERO, request)
            self._begin_sequence(self._probe, request, status)

    def _probe(self, send, request: ProbeRequest, status: MachineStatus) -> None:
        """Down until it touches, up a little, down again slowly, set zero, clear."""
        start = status.machine_position['z']
        work_offset = start - status.position['z']
        floor = rules.probe_floor(status, request.max_travel)
        top = inches_to_mm(start + request.max_travel)
        if status.knows_position:
            top = self._top_mm()

        def down_to(z: float, speed: float) -> Optional[float]:
            """The machine Z where it touched, or None."""
            for record in send(protocol.probe_down(inches_to_mm(z - work_offset),
                                                   inches_to_mm(speed))):
                result = protocol.probe_result(record)
                if result is not None and result[1]:
                    return self._fold.positions(result[0]).get('z')
            return None

        def up_to(z: float) -> None:
            send(protocol.machine_move({'z': min(inches_to_mm(z), top)}))

        fast, slow = self._profile.probe_speeds
        between, clear = self._profile.probe_lifts
        touch = down_to(floor, fast)
        if touch is not None:
            up_to(touch + between)
            touch = down_to(max(touch - between, floor), slow)
        if touch is None:
            up_to(start)
            with self._changing():
                self._fold.refuse(probe_no_touch(start - floor, raw='[PRB:...:0]'))
            return
        zero = {'z': touch - request.height}
        send(self._zero_at(zero))
        with self._changing():
            self._fold.zero_set_at(zero)
        up_to(touch + clear)

    def spindle_on(self, rpm: float) -> None:
        with self._doing:
            self._accept(Action.SPINDLE_ON, SpindleRequest(rpm=rpm))
            self._command(protocol.spindle_on(rpm))
            self.refresh()

    def spindle_off(self) -> None:
        with self._lock:
            rules.require(self._fold.status(), Action.SPINDLE_OFF, None, self._policy)
            state = self._fold.state()[0]
        if state == State.ALARM:
            # The board will take no G-code in an alarm, and has stopped the
            # spindle itself. To confirm at bring-up.
            self._accept(Action.SPINDLE_OFF)
        elif state == State.READY:
            with self._doing:
                self._accept(Action.SPINDLE_OFF)
                self._command(protocol.SPINDLE_OFF)
        else:
            # The board cannot turn the spindle off in the middle of a move
            # without stopping the move. Stopping both is the safe meaning.
            self.stop()
        self.refresh()

    def set_override(self, kind: OverrideKind, percent: int) -> None:
        kind = OverrideKind(kind)
        self._accept(Action.SET_OVERRIDE, OverrideRequest(kind=kind, percent=percent))
        table = protocol.FEED_OVERRIDE if kind == OverrideKind.FEED else protocol.SPINDLE_OVERRIDE
        with self._lock:
            now = self._fold.overrides[kind]
        for byte in override_bytes(table, now, percent):
            self._now(byte)
        with self._changing():
            self._fold.override_asked(kind, percent)
        self.refresh()

    def check_program(self, program: Program) -> None:
        self._begin_program(Action.CHECK_PROGRAM, program, is_check=True)

    def run_program(self, program: Program) -> None:
        program = checked(program, self.status())  # the checks before a cut
        self._begin_program(Action.RUN_PROGRAM, program, is_check=False)

    def _begin_program(self, action: Action, program: Program, is_check: bool) -> None:
        with self._doing:
            self._accept(action, program)
            with self._changing():
                self._fold.program_started(program, is_check)
                self._begin_job(ProgramRun(program, is_check).work, self)

    # --- The board passage ---

    def read_settings(self) -> List[BoardSetting]:
        with self._doing:
            self._accept(Action.READ_SETTINGS)
            self._read_settings()
            return board.describe(self._settings, self._details, self._known_good)

    def save_settings(self) -> None:
        with self._doing:
            self._accept(Action.SAVE_SETTINGS)
            if self._read_settings():
                with self._lock:
                    identity = self._fold.facts.identity
                self._known_good.save(self._settings, identity)

    def send_raw(self, line: str) -> List[str]:
        with self._doing:
            self._accept(Action.SEND_RAW, RawRequest(line=line))
            link, refused = self._link, False
            self._raw = replies = []
            try:
                if link is None:
                    raise LinkDown()
                link.send(line, COMMAND_SECONDS)
            except CommandError:
                refused = True          # its error line is among the replies
            except NoReplyError:
                replies.append(f'(no reply after {COMMAND_SECONDS:g} seconds)')
            except BoardError as error:
                replies.append(f'({error.message})')
            finally:
                self._raw = None
            if refused and not line.startswith('$'):
                self._clear_error()
            self.refresh()
            return list(replies)

    def board_log(self) -> List[str]:
        return self._traffic.lines()

    def _read_settings(self) -> bool:
        """Read the settings afresh. False, with a problem, if the board would not."""
        try:
            self._settings = board.settings_from(self.send(protocol.SETTINGS))
            if not self._details:
                self._details = board.details_from(self.send(protocol.SETTING_DETAILS))
        except CommandError as error:
            self._refused(error)
        except BoardError as error:
            self._failed(error)
        else:
            return True
        return False

    # --- Asking the rules, and telling whoever listens ---

    def _accept(self, action: Action, request=None) -> MachineStatus:
        """Ask the rules, on the status as it is now. Raises ``RefusedError``.
        Once accepted, a problem that was showing has been seen."""
        with self._changing():
            status = self._fold.status()
            rules.require(status, action, request, self._policy)
            said = '' if request is None or isinstance(request, Program) else f' {request.model_dump()}'
            self._traffic.note(f'{action.value}{said}')
            self._fold.accepted()
            return status

    @contextmanager
    def _changing(self):
        """Change what is known, under the lock; then, if the status is not what
        was last published, publish it and tell the listeners."""
        changed, listeners = None, []
        try:
            with self._lock:
                try:
                    yield
                finally:
                    snapshot = self._fold.status()
                    same = snapshot.model_copy(update={'as_of': self._published.as_of})
                    if same != self._published:
                        self._published = changed = snapshot
                        listeners = list(self._listeners)
                    self._heard.notify_all()
        finally:
            if changed is not None:
                for listener in listeners:
                    listener(changed)

    # --- What the board says ---

    def _on_record(self, record: Record) -> None:
        if isinstance(record, Welcome):
            self._welcomed.set()
        with self._changing():
            self._fold.hear(record)

    def _on_traffic(self, direction: str, text: str) -> None:
        self._traffic.hear(direction, text)
        raw = self._raw
        if raw is not None and direction == '<' and not text.startswith('<'):
            raw.append(text)

    def _on_lost(self, reason: str) -> None:
        with self._changing():
            self._fold.lost(reason)
            self._identified = False
        self._wake.set()

    # --- Talking to the board ---

    def send(self, line: str, timeout: Optional[float] = COMMAND_SECONDS,
             allowed: Optional[Callable[[], bool]] = None) -> List[Record]:
        """Send a line and wait for its reply. A G-code line the board refuses
        leaves it refusing every line after: that is cleared before the error
        is passed on."""
        link = self._link
        if link is None:
            raise LinkDown()
        try:
            return link.send(line, timeout, allowed)
        except CommandError:
            if not line.startswith('$'):
                self._clear_error()
            raise

    def _command(self, line: str, timeout: float = COMMAND_SECONDS) -> bool:
        """Send a line the rules allowed. True if the board took it. If not, the
        status says why: the action was accepted, so nothing is raised."""
        try:
            self.send(line, timeout)
        except CommandError as error:
            self._refused(error)
        except BoardError as error:
            self._failed(error)
        else:
            return True
        return False

    def _refused(self, error: CommandError) -> None:
        with self._changing():
            self._fold.refuse(self.refusal(error))

    def _failed(self, error: BoardError) -> None:
        """A line got no proper answer. An alarm, a lost link and Stop are each
        already in the status; only silence needs saying."""
        if isinstance(error, NoReplyError):
            with self._changing():
                self._fold.refuse(problem(ProblemKind.REFUSED, NO_ANSWER, raw=error.message))

    def refusal(self, error: CommandError) -> Problem:
        with self._lock:
            return self._fold.refusal(error.code, error.line)

    def _clear_error(self) -> None:
        """An empty line: after a refused line, the board takes nothing else first."""
        link = self._link
        try:
            if link is not None:
                link.send('', COMMAND_SECONDS)
        except BoardError:
            pass

    def _now(self, byte: bytes) -> None:
        """Send a real-time byte, ahead of everything."""
        link = self._link
        try:
            if link is not None:
                link.realtime(byte)
        except BoardError:
            pass    # the link has gone, and the status says so

    def ask(self, timeout: float = FRESH_SECONDS) -> None:
        """Ask for a status report and wait until one has been heard. Whatever
        the board said before the request has then been heard too."""
        with self._lock:
            if not self._fold.link_up:
                return
            heard = self._fold.reports
        self._now(protocol.STATUS_QUERY)
        with self._lock:
            self._heard.wait_for(
                lambda: self._fold.reports > heard or not self._fold.link_up, timeout)

    def wait_for(self, reached: Callable[[], bool], timeout: Optional[float] = None) -> bool:
        """Wait until ``reached``, looked at each time anything changes."""
        with self._lock:
            return self._heard.wait_for(lambda: reached() or self._closing.is_set(), timeout)

    def _restart(self) -> None:
        """Reset the board and wait for its welcome line. If it was moving, it
        halts without slowing and its position is no longer believed."""
        self._welcomed.clear()
        self._now(protocol.SOFT_RESET)
        self._welcomed.wait(RESTART_SECONDS)
        self.ask()

    def come_to_rest(self, sent: bool = False) -> None:
        """Stop everything as gently as it can be stopped, and leave the spindle
        off and the board ready to take a line. ``sent``: the stop byte has
        already gone."""
        if not sent:
            self._now(protocol.STOP)
        if not self._wait_still(STOP_SECONDS):
            self._restart()
            self._wait_still(STOP_SECONDS)
        with self._lock:
            state = self._fold.board_state
        if state in (IDLE, CHECK):
            self._clear_error()
        if state == CHECK:
            self.leave_check()
        self.ask()
        with self._lock:
            idle, spinning = self._fold.board_state == IDLE, self._fold.spindle_on
        if idle and spinning:
            # The stop byte is believed to stop the spindle. If it has not:
            try:
                self.send(protocol.SPINDLE_OFF)
            except BoardError:
                pass
            self.ask()
        with self._changing():
            fold = self._fold
            if fold.link_up and (fold.board_state not in STILL or fold.spindle_on):
                fold.refuse(problem(ProblemKind.REFUSED, NOT_STOPPED,
                                    raw=f'{fold.board_state}, spindle {fold.rpm:g}'))

    def _wait_still(self, seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while True:
            self.ask(min(FRESH_SECONDS, seconds))
            with self._lock:
                if not self._fold.link_up or self._fold.board_state in STILL:
                    return True
            if time.monotonic() >= deadline:
                return False

    def leave_check(self) -> None:
        """Turn check mode off. Doing so restarts the board, which must not lose
        work zero: if it has, the zero flags are cleared and the status says so."""
        with self._lock:
            before = dict(self._fold.wco)
            self._fold.expect_restart()
        self._welcomed.clear()
        try:
            self.send(protocol.CHECK_MODE)
        except BoardError:
            pass
        restarted = self._welcomed.wait(RESTART_SECONDS)
        self.ask()
        with self._changing():
            fold = self._fold
            fold.expect_restart(False)
            moved = [name for name, value in fold.wco.items()
                     if abs(value - before.get(name, value)) > 0.0005]
            if moved and fold.link_up:
                fold.lose_zero()
                fold.refuse(problem(
                    ProblemKind.UNKNOWN, 'Work zero changed during the check. Set it again',
                    raw=f"work offset moved on {', '.join(moved)}; restarted: {restarted}"))

    # --- Jobs: a homing, a move of several lines, a program ---

    def _begin_job(self, work: Callable, *given) -> None:
        job = Job()
        job.thread = threading.Thread(target=work, args=(*given, job), name='machine-job',
                                      daemon=True)
        self._job = job
        job.thread.start()

    def _begin_sequence(self, work: Callable, *given) -> None:
        """A plain move that takes more than one line. ``work`` is given a ``send``
        that keeps to a pause, and sends nothing once Stop has been pressed."""
        with self._changing():
            self._fold.sequence_started()
            self._begin_job(self._sequence, work, given)

    def _sequence(self, work: Callable, given: tuple, job: Job) -> None:
        def send(line: str) -> List[Record]:
            self.wait_for(lambda: not self._fold.hold_asked or job.stopping
                          or not self._fold.link_up)
            # As long as it takes: a probing move answers only when it has ended
            return self.send(line, timeout=None, allowed=lambda: not job.stopping)

        try:
            work(send, *given)
        except CommandError as error:
            self._refused(error)
        except BoardError as error:
            self._failed(error)     # an alarm, Stop, the link: the status has it
        finally:
            if job.stopping:
                self.come_to_rest(sent=True)
            self.ask()              # is the last of it still moving
            with self._changing():
                self._fold.sequence_ended()
                self._job = None

    def _home(self, letters: List[Optional[str]], job: Job) -> None:
        """Home each axis in turn. The board's ok to a homing command comes only
        when that homing has ended, and it answers nothing else meanwhile."""
        try:
            for letter in letters:
                try:
                    self.send(protocol.HOME + (letter or ''), HOMING_SECONDS,
                              allowed=lambda: not job.stopping)
                except CommandError as error:
                    self._refused(error)
                    break
                except NoReplyError as error:
                    with self._changing():
                        self._fold.refuse(problem(
                            ProblemKind.HOMING_FAILED, 'Homing did not finish in time',
                            raw=error.message))
                    break
                except BoardError:
                    break       # an alarm, a reset, Stop, the link: the status has it
                with self._changing():
                    self._fold.axis_homed(letter)
            if job.stopping:
                self.come_to_rest(sent=True)
        finally:
            self.ask()          # where it ended, before the status stops saying homing
            with self._changing():
                self._fold.homing_ended()
                self._job = None

    # What a program being sent needs (``run.Host``), beside send, ask, wait_for,
    # refusal, come_to_rest and leave_check above.

    def program_live(self) -> bool:
        return self._fold.run_live() and self._fold.link_up

    def paused(self) -> bool:
        return self._fold.hold_asked

    def answered(self, number: int) -> None:
        with self._lock:
            checking = self._fold.run is not None and self._fold.run.is_check
            if not checking:
                self._fold.program_answered(number)
                return
        with self._changing():
            self._fold.program_answered(number)

    def all_answered(self) -> None:
        with self._lock:
            self._fold.idle_streak = 0

    def at_rest(self) -> bool:
        return self._fold.idle_streak >= 2

    def alarmed_at(self, number: int, text: str) -> None:
        """An alarm was the board's answer to this program line. If it is the
        edge of the table, the problem names the line."""
        with self._changing():
            fold = self._fold
            if fold.board_state == ALARM and fold.alarm_code is not None \
                    and self._profile.alarm(fold.alarm_code).kind == ProblemKind.OFF_TABLE:
                fold.alarm_detail = fold.alarm_problem(
                    line=number, line_text=text,
                    sentence=f'Line {number} of the program would go past the edge of the table')

    def end_program(self, outcome: ProgramOutcome, why: Optional[Problem]) -> None:
        with self._changing():
            self._fold.program_ended(outcome, why)
            self._job = None

    # --- Keeping the connection ---

    def _keep(self) -> None:
        while not self._closing.is_set():
            link = self._link
            if link is None or not link.connected:
                self._connect()
            elif not self._identified and self._identify_tries < IDENTIFY_TRIES:
                self._identify()
            self._wake.wait(self._retry_seconds)
            self._wake.clear()

    def _connect(self) -> None:
        if self._link is not None:
            self._link.stop()
            self._link = None
        try:
            link = Link(self._open_transport(), self._on_record, on_lost=self._on_lost,
                        traffic_log=self._traffic_log, poll_seconds=self._poll_seconds,
                        on_traffic=self._on_traffic)
            link.start()
        except BoardError as error:
            with self._changing():
                self._fold.not_found(error.message)
            return
        self._identified, self._identify_tries = False, 0
        self._link = link
        with self._changing():
            self._fold.opened()
        # The poll asks for status; the first report is what says we are connected.
        self.wait_for(lambda: self._fold.link_up or not link.connected, RESTART_SECONDS)
        self._identify()

    def _identify(self) -> None:
        """Read what the board says of itself. Only a still board will answer;
        one found moving is read when it stops."""
        if not self._doing.acquire(timeout=self._retry_seconds):
            return
        try:
            with self._lock:
                still = self._fold.board_state in (IDLE, ALARM)
                if not (self._fold.link_up and still and self._job is None):
                    return
                self._identify_tries += 1
            try:
                identity, axes = board.identity_from(self.send(protocol.BUILD_INFO))
                self._settings = board.settings_from(self.send(protocol.SETTINGS))
            except BoardError:
                with self._lock:
                    self._heard.notify_all()
                return
            facts = board.facts_from(self._settings, identity, axes, self._profile)
            # The board's own names for things: wanted, but it works without them
            texts = {}
            for tag, line in (('SETTING', protocol.SETTING_DETAILS),
                              ('ALARMCODE', protocol.ALARM_CODES),
                              ('ERRORCODE', protocol.ERROR_CODES)):
                try:
                    texts[tag] = self.send(line)
                except BoardError:
                    texts[tag] = []
            self._details = board.details_from(texts['SETTING']) or self._details
            with self._changing():
                self._fold.facts = facts
                self._fold.alarm_texts = board.code_texts_from(texts['ALARMCODE'], 'ALARMCODE')
                self._fold.error_texts = board.code_texts_from(texts['ERRORCODE'], 'ERRORCODE')
                self._identified = True
        finally:
            self._doing.release()
