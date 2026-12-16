"""A simulated grblHAL controller, for building and testing without the machine.

It answers lines and real-time bytes, moves its position over time, and has
switches a test (or the kit's ``--sim``) can press: ``press('X')``, ``press('E')``
for the E-stop, ``press('P')`` for the probe. ``SimRig`` gives it the same rig as
the fake machine.

**How far to trust it.** It was first written from grblHAL's documentation. On 14
December 2026 it was corrected against grblHAL's own firmware running on a desk
(``tests/machine/captures/grblhal-simulator.json``): the sticky error, check mode,
the status report's fields, feed hold, the stop byte, reset, line numbers and the
planner's 100 blocks are as that firmware does them. So are two things added for
the mapper (unit 03) and then seen on that firmware: a spindle command waits for
the moves before it, and the feed override slows cutting moves and leaves rapids
alone. A pulled cable is still a guess. What that firmware could not
show is still a guess, marked GUESS below: everything about switches, the E-stop
and homing. Where the real PicoBOB differs, bring-up changes this file to match.
"""
from dataclasses import dataclass, replace
import math
import re
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from machine.grbl import protocol
from machine.grbl.errors import TransportError
from machine.rig import Rig
from src.utils.units import inches_to_mm

MM_PER_INCH = inches_to_mm(1.0)
WELCOME = "GrblHAL 1.1f ['$' or '$HELP' for help]"
PIN_ORDER = 'XYZABCPDHRSE'
HOMING_SECONDS = 2.0        # for each axis
PLANNER_BLOCKS = 100        # moves the board takes in ahead of the tool
HOLD_SLOWING_SECONDS = 0.3  # how long a feed hold reports Hold:1 before Hold:0

# (value, group, name, unit). A fresh board: soft limits, hard limits and homing off.
DEFAULT_SETTINGS: Dict[int, Tuple[str, str, str, str]] = {
    5: ('0', 'Limits', 'Invert limit inputs', 'mask'),
    10: ('511', 'General', 'Status report options', 'mask'),
    13: ('0', 'General', 'Report in inches', 'boolean'),
    20: ('0', 'Limits', 'Soft limits enable', 'boolean'),
    21: ('0', 'Limits', 'Hard limits enable', 'mask'),
    22: ('0', 'Homing', 'Homing cycle', 'mask'),
    23: ('0', 'Homing', 'Homing direction invert', 'mask'),
    24: ('25.0', 'Homing', 'Homing locate feed rate', 'mm/min'),
    25: ('500.0', 'Homing', 'Homing search seek rate', 'mm/min'),
    27: ('1.000', 'Homing', 'Homing switch pull-off distance', 'mm'),
    30: ('24000.000', 'Spindle', 'Maximum spindle speed', 'RPM'),
    31: ('0.000', 'Spindle', 'Minimum spindle speed', 'RPM'),
    100: ('250.000', 'X-axis', 'X-axis travel resolution', 'step/mm'),
    101: ('250.000', 'Y-axis', 'Y-axis travel resolution', 'step/mm'),
    102: ('250.000', 'Z-axis', 'Z-axis travel resolution', 'step/mm'),
    103: ('250.000', 'A-axis', 'A-axis travel resolution', 'step/deg'),
    110: ('5000.000', 'X-axis', 'X-axis maximum rate', 'mm/min'),
    111: ('5000.000', 'Y-axis', 'Y-axis maximum rate', 'mm/min'),
    112: ('2500.000', 'Z-axis', 'Z-axis maximum rate', 'mm/min'),
    113: ('3600.000', 'A-axis', 'A-axis maximum rate', 'deg/min'),
    120: ('100.000', 'X-axis', 'X-axis acceleration', 'mm/sec^2'),
    121: ('100.000', 'Y-axis', 'Y-axis acceleration', 'mm/sec^2'),
    122: ('100.000', 'Z-axis', 'Z-axis acceleration', 'mm/sec^2'),
    123: ('100.000', 'A-axis', 'A-axis acceleration', 'deg/sec^2'),
    130: ('800.000', 'X-axis', 'X-axis maximum travel', 'mm'),
    131: ('550.000', 'Y-axis', 'Y-axis maximum travel', 'mm'),
    132: ('110.000', 'Z-axis', 'Z-axis maximum travel', 'mm'),
    133: ('0.000', 'A-axis', 'A-axis maximum travel', 'deg'),
    376: ('1', 'General', 'Rotary axes', 'mask'),
}

ERROR_TEXT = {
    3: "Grbl '$' system command was not recognized or supported.",
    5: 'Homing cycle failure. Homing is not enabled via settings.',
    8: "Grbl '$' command cannot be used unless Grbl is IDLE.",
    9: 'G-code commands are locked out during alarm or jog state.',
    15: 'Jog target exceeds machine travel. Jog command has been ignored.',
    16: "Jog command with no '=' or contains prohibited g-code.",
    20: 'Unsupported or invalid g-code command found in block.',
    22: 'Feed rate has not yet been set or is undefined.',
    2: 'Missing the expected G-code word value or numeric value format is not valid.',
    33: 'Motion command target is invalid.',
    50: 'Emergency stop active.',
}
ALARM_TEXT = {
    1: 'Hard limit has been triggered. Machine position is likely lost due to sudden halt. '
       'Re-homing is highly recommended.',
    2: 'Soft limit alarm. G-code motion target exceeds machine travel. Machine position retained.',
    3: 'Reset while in motion. Machine position is likely lost due to sudden halt. '
       'Re-homing is highly recommended.',
    4: 'Probe fail. Probe is not in the expected initial state before starting probe cycle.',
    6: 'Homing fail. The active homing cycle was reset.',
    9: 'Homing fail. Could not find limit switch within search distances.',
    10: 'EStop asserted. Clear and reset',
}

_WORD = re.compile(r'([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))')
_ACCEPTED_G = {0, 1, 2, 3, 4, 10, 17, 20, 21, 38, 40, 49, 53, 54, 61, 64, 80, 90, 91, 94}
_ACCEPTED_M = {0, 1, 2, 3, 4, 5, 8, 9, 30}
_STATE_FOR = {'jog': 'Jog', 'run': 'Run', 'home': 'Home', 'dwell': 'Idle'}

# Status of a line: 0 is ok, a number is error:N, None means no reply now (a
# reply comes later, or an alarm has said it all).
Reply = Optional[int]


@dataclass
class _Motion:
    kind: str                       # jog, run, home or dwell
    start: Dict[str, float]
    target: Dict[str, float]
    duration: float                 # simulated seconds
    feed: float                     # mm per minute
    started: float = 0.0
    reply: Optional[str] = None     # sent when the motion finishes
    line: Optional[int] = None      # its N number, if it had one
    arc: Optional[Tuple[float, float, float, float, float]] = None  # cx, cy, r, angle, sweep
    homes: str = ''                 # the axes this motion homes
    fails: bool = False             # a homing that never finds its switch
    rapid: bool = False             # a G0: the feed override leaves it alone
    spindle: Optional[float] = None  # the spindle speed to set when this is reached


class SimulatedGrbl:
    """The controller. Feed it bytes; take its output."""

    def __init__(self, axes: str = 'XYZA', settings: Optional[Dict[int, str]] = None,
                 shared_limits: Sequence[Sequence[str]] = (('X', 'Z'),), speed: float = 1.0,
                 board: str = 'PicoBOB', clock: Callable[[], float] = time.monotonic,
                 homing_axes: str = 'XYZ'):
        self.axes = list(axes)
        self.board = board
        self.homing_axes = [axis for axis in homing_axes if axis in self.axes]
        self.settings = {number: entry[0] for number, entry in DEFAULT_SETTINGS.items()}
        self.settings.update({number: str(value) for number, value in (settings or {}).items()})
        self.shared_limits = [set(group) for group in shared_limits]
        self.speed = speed
        self._clock = clock
        self._lock = threading.RLock()
        self._out = bytearray()
        self._line = bytearray()
        self.position = {axis: 0.0 for axis in self.axes}       # machine, mm (degrees for A)
        self.work_offset = {axis: 0.0 for axis in self.axes}
        self.pressed: set = set()
        self.puck: Optional[float] = None   # the machine Z (mm) of the probe's puck
        self.axes_homed: set = set()
        self.spindle = 0.0
        self.lines: List[str] = []                               # every line received
        self._motion: Optional[_Motion] = None
        self._queue: List[_Motion] = []
        self._backlog: List[str] = []       # lines waiting for the board to have room
        self._blocker: Optional[_Motion] = None  # a dwell or homing: nothing else is read
        self._held = False
        self._held_at = 0.0
        self._check = False
        self._error = 0                     # the sticky error: see _handle_line
        self._ln: Optional[int] = None
        self._check_target: Dict[str, float] = {}   # where a checked program has got to
        self._reports = 0
        self._feed_override, self._spindle_override = 100, 100
        self._report_overrides = False      # say them in the next report: they changed
        self._said_spindle = False          # what the last report said of the spindle
        self._scale, self._absolute, self._motion_mode, self._feed = 1.0, True, 0, 0.0
        self._fail_next: Optional[str] = None
        self._fail_line: Optional[int] = None
        self._lines_since_fail_set = 0
        # With "homing on startup required" the board powers up locked
        self.state = 'Alarm' if int(self._number(protocol.SETTING_HOMING)) & 4 else 'Idle'

    @property
    def homed(self) -> bool:
        return bool(self.homing_axes) and self.axes_homed >= set(self.homing_axes)

    # --- For tests, the rig and the command line ---

    def press(self, pin: str) -> None:
        """Press a limit switch ('X', 'Y', 'Z'), the E-stop ('E') or the probe ('P').
        GUESS: how the board answers a switch is not known until bring-up."""
        with self._lock:
            self._advance()
            pin = pin.upper()
            self.pressed |= self._wired_with(pin)
            if pin == 'E':
                self._alarm(10)
            elif (pin != 'P' and self._on(protocol.SETTING_HARD_LIMITS)
                  and self.state not in ('Alarm', 'Home')):
                self._alarm(1)

    def release(self, pin: str) -> None:
        with self._lock:
            self.pressed -= self._wired_with(pin.upper())

    def fail_next(self, action: str) -> None:
        """Make the next homing ('home'), jog ('jog') or other line fail."""
        with self._lock:
            self._fail_next = action if action in ('home', 'jog') else 'line'

    def fail_line(self, number: int) -> None:
        """Refuse a program line to come: the one numbered N<number>, or the
        ``number``-th G-code line from now if lines carry no N."""
        with self._lock:
            self._fail_line = number
            self._lines_since_fail_set = 0

    def power_off(self) -> None:
        """The cable pulled out. The PicoBOB is powered through it, so the board
        dies: motion ends at once and it comes back as if just switched on, its
        saved settings and work offset kept. GUESS: to be seen at bring-up."""
        with self._lock:
            self._halt('Idle')
            self._line.clear()
            self._out.clear()
            self.spindle = 0.0
            self.axes_homed = set()
            self._check, self._error, self._ln, self._reports = False, 0, None, 0
            self._feed_override, self._spindle_override = 100, 100
            self._scale, self._absolute, self._motion_mode, self._feed = 1.0, True, 0, 0.0
            if 'E' in self.pressed or int(self._number(protocol.SETTING_HOMING)) & 4:
                self.state = 'Alarm'

    def take_output(self) -> bytes:
        with self._lock:
            self._advance()
            data = bytes(self._out)
            self._out.clear()
            return data

    # --- Bytes in ---

    def feed(self, data: bytes) -> None:
        with self._lock:
            self._advance()
            for value in data:
                byte = bytes([value])
                if byte == protocol.STATUS_QUERY:
                    if self.state != 'Home':        # silent while homing
                        self._emit(self._status())
                elif byte == protocol.FEED_HOLD:
                    self._feed_hold()
                elif byte == protocol.CYCLE_START:
                    self._resume()
                elif byte == protocol.SOFT_RESET:
                    self._reset()
                elif byte == protocol.STOP:
                    self._stop()
                elif byte == protocol.JOG_CANCEL:
                    if self.state == 'Jog':
                        self._halt('Idle')
                elif value >= 0x80:
                    self._override(byte)
                elif byte == b'\n':
                    text = self._line.decode('ascii', 'replace')
                    self._line.clear()
                    self.lines.append(text)
                    self._backlog.append(text.strip().upper())
                    self._drain()
                elif byte != b'\r':
                    self._line += byte

    # --- Time ---

    def _now(self) -> float:
        return self._clock() * self.speed

    def _advance(self) -> None:
        """Finish any motion whose time is up, start the next one queued, and read
        any lines that were waiting for room."""
        while self._motion and not self._held:
            motion = self._motion
            end = motion.started + motion.duration
            if self._now() < end:
                break
            self.position = dict(motion.target)
            self._motion = None
            if motion.spindle is not None:
                self.spindle = motion.spindle
            if motion is self._blocker:
                self._blocker = None
            if motion.kind == 'home' and not self._finish_homing(motion):
                return
            if motion.reply:
                self._emit(motion.reply)
            if self._queue:
                self._begin(self._queue.pop(0), end)
            elif self.state != 'Alarm':
                self.state = 'Check' if self._check else 'Idle'
            self._drain()
        self._drain()

    def _finish_homing(self, motion: _Motion) -> bool:
        if motion.fails:
            self._alarm(9)
            return False
        self.axes_homed |= set(motion.homes)
        return True

    def _busy(self) -> bool:
        """Is the board not reading lines: mid dwell or homing, or its planner full."""
        if self._blocker is not None:
            return True
        return len(self._queue) + (1 if self._motion else 0) >= PLANNER_BLOCKS

    def _drain(self) -> None:
        while self._backlog and not self._busy():
            self._handle_line(self._backlog.pop(0))

    def _current_position(self) -> Dict[str, float]:
        motion = self._motion
        if not motion or motion.duration <= 0:
            return dict(self.position)
        if self._held:
            return dict(motion.start)
        fraction = min(1.0, max(0.0, (self._now() - motion.started) / motion.duration))
        return self._along(motion, fraction)

    def _along(self, motion: _Motion, fraction: float) -> Dict[str, float]:
        here = {axis: motion.start[axis] + (motion.target[axis] - motion.start[axis]) * fraction
                for axis in self.axes}
        if motion.arc:
            cx, cy, radius, angle, sweep = motion.arc
            here['X'] = cx + radius * math.cos(angle + sweep * fraction)
            here['Y'] = cy + radius * math.sin(angle + sweep * fraction)
        return here

    def _begin(self, motion: _Motion, at: float) -> None:
        motion.started = at
        self._motion = motion
        self._ln = motion.line
        if motion.kind != 'dwell' or self.state not in ('Check',):
            self.state = _STATE_FOR[motion.kind]

    def _move(self, kind: str, target: Dict[str, float], feed: float,
              reply: Optional[str] = None, seconds: Optional[float] = None,
              line: Optional[int] = None, arc=None, length: Optional[float] = None) -> _Motion:
        last = self._last_target()
        if length is None:
            length = math.sqrt(sum((target[axis] - last[axis]) ** 2 for axis in self.axes))
        duration = seconds if seconds is not None else (length / feed * 60.0 if feed > 0 else 0.0)
        motion = _Motion(kind, dict(last), dict(target), duration, feed, reply=reply,
                         line=line, arc=arc)
        if self._motion:
            self._queue.append(motion)
        else:
            self._begin(motion, self._now())
        return motion

    def _halt(self, state: str) -> None:
        """Stop where it is and drop everything queued or waiting."""
        self.position = self._current_position()
        self._motion, self._queue, self._held = None, [], False
        self._backlog, self._blocker = [], None
        self.state = state

    # --- Real-time commands ---

    def _feed_hold(self) -> None:
        """As the firmware on a desk did it: a hold acts on a run and on an idle
        board, and is ignored during a jog. GUESS: ignored during homing."""
        if self.state == 'Run' and self._motion:
            self._motion = self._rest_of(self._motion)
            self.position = dict(self._motion.start)
        elif self.state != 'Idle':
            return
        self._held, self._held_at = True, self._now()
        self.state = 'Hold'

    def _rest_of(self, motion: _Motion) -> _Motion:
        """What is left of a motion under way, as a motion starting here and now."""
        here = self._current_position()
        left = max(0.0, motion.started + motion.duration - self._now())
        done = 1.0 - (left / motion.duration if motion.duration else 0.0)
        arc = motion.arc
        if arc:
            cx, cy, radius, angle, sweep = arc
            arc = (cx, cy, radius, angle + sweep * done, sweep * (1.0 - done))
        return replace(motion, start=here, duration=left, started=self._now(), arc=arc)

    def _override(self, byte: bytes) -> None:
        """A feed or spindle override byte. The feed override stretches or
        shortens the cutting moves still to do; rapids are left alone. As the
        firmware on a desk did it (the capture's ``feed_override`` step)."""
        steps = {'reset': None, '+10': 10, '-10': -10, '+1': 1, '-1': -1}
        for table, feed in ((protocol.FEED_OVERRIDE, True), (protocol.SPINDLE_OVERRIDE, False)):
            for name, value in table.items():
                if value != byte:
                    continue
                now = self._feed_override if feed else self._spindle_override
                wanted = 100 if steps[name] is None else min(200, max(10, now + steps[name]))
                if feed:
                    self._set_feed_override(wanted)
                else:
                    self._spindle_override = wanted
                self._report_overrides = True

    def _set_feed_override(self, percent: int) -> None:
        slower = self._feed_override / percent
        self._feed_override = percent
        motion = self._motion
        if motion and motion.kind == 'run' and not motion.rapid:
            if not self._held:
                motion = self._motion = self._rest_of(motion)
            motion.duration *= slower
            motion.feed /= slower
        for queued in self._queue:
            if queued.kind == 'run' and not queued.rapid:
                queued.duration *= slower
                queued.feed /= slower

    def _resume(self) -> None:
        if self.state != 'Hold':
            return
        self._held = False
        self._emit('[MSG:]')
        if self._motion:
            self._motion.started = self._now()
            self.state = _STATE_FOR[self._motion.kind]
        else:
            self.state = 'Idle'

    def _stop(self) -> None:
        """grblHAL's stop byte: everything ends where it is, with no alarm and no
        restart. GUESS: during homing it does what a reset does."""
        if self.state == 'Alarm':
            return
        if self.state == 'Home':
            return self._reset()
        self._halt('Check' if self._check else 'Idle')
        self.spindle = 0.0
        self._emit('[MSG:Stop]')

    def _reset(self) -> None:
        """A reset. Seen on the firmware on a desk: during a run it raises alarm 3
        (not every time), during a jog it does not; the position is kept either
        way. GUESS: during homing, alarm 6; with the E-stop in, alarm 10 again."""
        running = self.state == 'Run'
        homing = self.state == 'Home'
        locked = self.state == 'Alarm'
        self._halt('Idle')
        self._line.clear()
        self.spindle = 0.0
        self._reports = 0
        self._check, self._error, self._ln = False, 0, None
        self._scale, self._absolute, self._motion_mode, self._feed = 1.0, True, 0, 0.0
        if homing:
            self.axes_homed = set()
            self._emit('ALARM:6')
        elif running:
            self.axes_homed = set()
            self._emit('ALARM:3')
        self._emit('')
        self._emit(WELCOME)
        if 'E' in self.pressed:
            self.state = 'Alarm'
            self._emit('ALARM:10')
        elif homing or running or locked:
            self.state = 'Alarm'
            self._emit("[MSG:'$H'|'$X' to unlock]")

    def _alarm(self, code: int) -> None:
        self._halt('Alarm')
        self.spindle = 0.0
        if code not in (2, 4):
            self.axes_homed = set()
        self._emit(f'ALARM:{code}')

    # --- Lines ---

    def _handle_line(self, text: str) -> None:
        """One line. After a G-code line is refused, every G-code line after it is
        refused with the same error, until an empty line or a ``$`` command: that
        is how grblHAL stops a program at its first bad line."""
        if not text:
            status: Reply = 0
        elif text.startswith('$'):
            status = self._system(text)
        elif self.state in ('Alarm', 'Jog'):
            status = 9
        elif self._error:
            status = self._error
        else:
            status = self._gcode(text)
        if status is None:
            return
        self._error = status
        self._emit('ok' if status == 0 else f'error:{status}')

    def _system(self, text: str) -> Reply:
        if text.startswith('$J='):
            return self._jog(text[3:])
        assignment = re.fullmatch(r'\$(\d+)=(.+)', text)
        if assignment:
            if self.state not in ('Idle', 'Alarm'):
                return 8
            self.settings[int(assignment.group(1))] = assignment.group(2).strip()
            return 0
        reports = {
            '$I': self._build_info, '$$': self._settings_report, '$#': self._offsets,
            '$G': self._modal, '$ES': self._setting_details,
            '$EA': lambda: [f'[ALARMCODE:{c}||{t}]' for c, t in sorted(ALARM_TEXT.items())],
            '$EE': lambda: [f'[ERRORCODE:{c}||{t}]' for c, t in sorted(ERROR_TEXT.items())],
        }
        if text in reports:
            for line in reports[text]():
                self._emit(line)
            return 0
        if text == '$X':
            if 'E' in self.pressed:
                return 50
            if self.state == 'Alarm':
                self.state = 'Idle'
                self._emit('[MSG:Caution: Unlocked]')
            return 0
        if text == '$C':
            return self._toggle_check()
        if text == '$H' or (len(text) == 3 and text.startswith('$H') and text[2] in self.axes):
            return self._home(self.homing_axes if text == '$H' else [text[2]])
        return 3

    def _toggle_check(self) -> Reply:
        if self._check:
            self._emit('[MSG:Disabled]')
            self._emit('ok')
            self._reset()               # leaving check mode restarts the board
            return None
        if self.state != 'Idle':
            return 8
        self._check, self.state = True, 'Check'
        self._check_target = dict(self.position)
        self._emit('[MSG:Enabled]')
        return 0

    def _home(self, axes: List[str]) -> Reply:
        """GUESS, all of it: homing could not be tried on the firmware on a desk."""
        if not self._on(protocol.SETTING_HOMING):
            return 5
        if 'E' in self.pressed:
            return 50
        if self.state not in ('Idle', 'Alarm'):
            return 8
        if any(axis not in self.homing_axes for axis in axes):
            return 5
        fails, self._fail_next = self._fail_next == 'home', (
            None if self._fail_next == 'home' else self._fail_next)
        pull_off = self._number(27)
        self.state = 'Idle'
        target = dict(self.position)
        for axis in axes:
            target[axis] = -pull_off
        motion = self._move('home', target, 0.0, reply='ok',
                            seconds=HOMING_SECONDS * len(axes))
        motion.homes, motion.fails = ''.join(axes), fails
        self._blocker = motion
        return None

    def _jog(self, text: str) -> Reply:
        if self.state == 'Alarm':
            return 9
        if self.state not in ('Idle', 'Jog'):
            return 8
        if self._fail_next == 'jog':
            self._fail_next = None
            return 16
        words = _WORD.findall(text)
        codes = {int(float(value)) for letter, value in words if letter == 'G'}
        scale = MM_PER_INCH if 20 in codes else 1.0
        feed = next((float(value) * scale for letter, value in words if letter == 'F'), 0.0)
        if feed <= 0:
            return 22
        start = self._last_target()
        target = dict(start)
        for letter, value in words:
            if letter in self.axes:
                amount = float(value) * (1.0 if self._rotary(letter) else scale)
                if 53 in codes:
                    target[letter] = amount
                elif 90 in codes:
                    target[letter] = amount + self.work_offset[letter]
                else:
                    target[letter] = start[letter] + amount
        if not self._inside_travel(target):
            return 15
        self._move('jog', target, feed)
        return 0

    def _gcode(self, text: str) -> Reply:
        if _WORD.sub('', text).strip():
            return 2
        words = _WORD.findall(text)
        number = next((int(float(value)) for letter, value in words if letter == 'N'), None)
        self._lines_since_fail_set += 1
        if self._fail_line is not None and self._fail_line in (
                number, None if number is not None else self._lines_since_fail_set):
            self._fail_line = None
            return 20
        if self._fail_next == 'line':
            self._fail_next = None
            return 20
        g_codes = [int(float(value)) for letter, value in words if letter == 'G']
        m_codes = [int(float(value)) for letter, value in words if letter == 'M']
        if set(g_codes) - _ACCEPTED_G or set(m_codes) - _ACCEPTED_M:
            return 20
        values = {letter: float(value) for letter, value in words if letter not in 'GMN'}

        if 20 in g_codes:
            self._scale = MM_PER_INCH
        if 21 in g_codes:
            self._scale = 1.0
        if 90 in g_codes:
            self._absolute = True
        if 91 in g_codes:
            self._absolute = False
        for mode in (0, 1, 2, 3):
            if mode in g_codes:
                self._motion_mode = mode
        if 'F' in values:
            self._feed = values['F'] * self._scale
        if not self._motion:
            self._ln = number
        axis_words = {letter: value for letter, value in values.items() if letter in self.axes}
        if not self._check:
            highest = self._number(protocol.SETTING_MAX_SPINDLE) or values.get('S', 0.0)
            spindle = None
            if 3 in m_codes or 4 in m_codes:
                spindle = min(values.get('S', self.spindle), highest)
            elif 'S' in values and self.spindle:
                spindle = min(values['S'], highest)
            if 5 in m_codes or 30 in m_codes or 2 in m_codes:
                spindle = 0.0
            if spindle is not None:
                if (self._motion or self._queue) and not axis_words and 4 not in g_codes:
                    # As the firmware on a desk did it: a spindle command waits
                    # for the moves before it, and its ok comes only then.
                    wait = self._move('dwell', self._last_target(), 0.0, reply='ok',
                                      seconds=0.0, line=number)
                    wait.spindle = spindle
                    self._blocker = wait
                    return None
                self.spindle = spindle

        if 4 in g_codes:
            if self._check:
                return 0
            # P is in seconds (timed on the firmware on a desk). Nothing else is
            # read until the dwell is over, and the board reports Idle meanwhile.
            self._blocker = self._move('dwell', self._last_target(), 0.0, reply='ok',
                                       seconds=values.get('P', 0.0), line=number)
            return None
        if 10 in g_codes:
            here = self._current_position()
            for letter, value in axis_words.items():
                amount = self._to_mm(letter, value)
                # L2: zero is at this machine position. L20: here is this
                self.work_offset[letter] = (amount if values.get('L') == 2
                                            else here[letter] - amount)
            self._reports = 0           # the new offset is in the next report
            return 0
        # An arc with I or J and no axis word is a full circle, back to where it
        # starts (seen on the firmware on a desk, with unit 07's proving set)
        full_circle = self._motion_mode in (2, 3) and ('I' in values or 'J' in values)
        if not axis_words and not full_circle:
            return 0

        start = self._last_target()
        target = dict(start)
        for letter, value in axis_words.items():
            amount = self._to_mm(letter, value)
            if 53 in g_codes:
                target[letter] = amount
            elif self._absolute:
                target[letter] = amount + self.work_offset[letter]
            else:
                target[letter] = start[letter] + amount
        feed = (self._rapid_rate() if self._motion_mode == 0 and 38 not in g_codes
                else self._feed)
        if feed <= 0:
            return 22
        arc = length = None
        if self._motion_mode in (2, 3):
            arc = self._arc(start, target, values)
            if arc is None:
                return 33
            length = math.hypot(arc[2] * arc[4], target.get('Z', 0.0) - start.get('Z', 0.0))
        if self._check:
            self._check_target = target
            return 0
        if not self._inside_travel(target):
            self._alarm(2)
            return None
        if 38 in g_codes:
            return self._probe(start, target, self._feed, number)
        rapid = self._motion_mode == 0
        if not rapid:
            feed *= self._feed_override / 100.0
        self._move('run', target, feed, line=number, arc=arc, length=length).rapid = rapid
        return 0

    def _probe(self, start, target, feed: float, number: Optional[int]) -> Reply:
        """G38.3: down until the probe touches. GUESS, all of it: that it answers
        only when the motion has ended, says [PRB:...] first, and does not alarm
        when nothing is touched, but does (4) if it was touching to begin with."""
        if self._touched_at(start['Z']):
            self._alarm(4)
            return None
        touched = self.puck is not None and target['Z'] <= self.puck
        if touched:
            target = dict(target, Z=self.puck)
        where = ','.join(f'{target[axis]:.3f}' for axis in self.axes)
        self._blocker = self._move('run', target, feed, line=number,
                                   reply=f'[PRB:{where}:{int(touched)}]\r\nok')
        return None

    def _touched_at(self, z: float) -> bool:
        return 'P' in self.pressed or (self.puck is not None and z <= self.puck + 1e-6)

    def _arc(self, start, target, values):
        """The arc about the centre I, J gives; None if the end is not on its circle."""
        if 'I' not in values and 'J' not in values:
            return None
        cx = start['X'] + values.get('I', 0.0) * self._scale
        cy = start['Y'] + values.get('J', 0.0) * self._scale
        radius = math.hypot(start['X'] - cx, start['Y'] - cy)
        # grbl's own test: off by more than 0.005 mm, and by more than 0.5 mm or
        # a thousandth of the radius
        off = abs(math.hypot(target['X'] - cx, target['Y'] - cy) - radius)
        if off > 0.005 and (off > 0.5 or off > 0.001 * radius):
            return None
        angle = math.atan2(start['Y'] - cy, start['X'] - cx)
        sweep = math.atan2(target['Y'] - cy, target['X'] - cx) - angle
        if self._motion_mode == 2 and sweep >= -1e-9:
            sweep -= 2 * math.pi
        elif self._motion_mode == 3 and sweep <= 1e-9:
            sweep += 2 * math.pi
        return cx, cy, radius, angle, sweep

    # --- Reports ---

    def _status(self) -> str:
        here = self._current_position()
        inches = self._on(protocol.SETTING_REPORT_INCHES)

        def shown(axis: str, value: float) -> str:
            if inches and not self._rotary(axis):
                return f'{value / MM_PER_INCH:.4f}'
            return f'{value:.3f}'

        moving = self._motion is not None and not self._held and self._motion.kind != 'dwell'
        feed = self._motion.feed if moving else 0.0
        state = self.state
        if state == 'Hold':
            slowing = self._motion and self._now() - self._held_at < HOLD_SLOWING_SECONDS
            state = 'Hold:1' if slowing else 'Hold:0'
        used = len(self._queue) + (1 if self._motion and self._motion.kind != 'dwell' else 0)
        fields = [state, 'MPos:' + ','.join(shown(a, here[a]) for a in self.axes),
                  f'Bf:{max(0, PLANNER_BLOCKS - used)},1023']
        if self._ln is not None:
            fields.append(f'Ln:{self._ln}')
        fields.append(f'FS:{feed / (MM_PER_INCH if inches else 1):.0f},{self.spindle:.0f}')
        active = self.pressed | ({'P'} if self._touched_at(here['Z']) else set())
        if active:
            fields.append('Pn:' + ''.join(pin for pin in PIN_ORDER if pin in active))
        # Like grbl, the work offset and overrides come only now and then, and
        # when they change. The spindle's state (A:) comes when it changes.
        if self._reports % 10 == 0:
            fields.append('WCO:' + ','.join(shown(a, self.work_offset[a]) for a in self.axes))
            if self._on(protocol.SETTING_HOMING):
                fields.append(f'H:{int(self.homed)}')
        elif self._reports % 10 == 1 or self._report_overrides:
            fields.append(f'Ov:{self._feed_override},100,{self._spindle_override}')
            self._report_overrides = False
        if bool(self.spindle) != self._said_spindle or self._reports % 10 == 1:
            fields.append('A:S' if self.spindle else 'A:')
            self._said_spindle = bool(self.spindle)
        self._reports += 1
        return '<' + '|'.join(fields) + '>'

    def _build_info(self) -> List[str]:
        return ['[VER:1.1f.20261212:]', '[OPT:VNML+,100,1024,%d,0]' % len(self.axes),
                f'[AXS:{len(self.axes)}:{"".join(self.axes)}]',
                '[NEWOPT:ENUMS,RT+,HOME,ES,SED]', '[FIRMWARE:grblHAL]',
                '[NVS STORAGE:*FLASH]', '[DRIVER:RP2040]', '[DRIVER VERSION:261212]',
                f'[BOARD:{self.board}]']

    def _settings_report(self) -> List[str]:
        return [f'${number}={self.settings[number]}' for number in sorted(self.settings)]

    def _setting_details(self) -> List[str]:
        return [f'[SETTING:{number}|{group}|{name}|{unit}|6|###0.000||]'
                for number, (_, group, name, unit) in sorted(DEFAULT_SETTINGS.items())]

    def _offsets(self) -> List[str]:
        zeros = ','.join('0.000' for _ in self.axes)
        g54 = ','.join(f'{self.work_offset[a]:.3f}' for a in self.axes)
        return ([f'[G54:{g54}]']
                + [f'[G{n}:{zeros}]' for n in (55, 56, 57, 58, 59, '59.1', '59.2', '59.3',
                                               28, 30, 92)]
                + [f'[TLO:{zeros}]', f'[PRB:{zeros}:0]'])

    def _modal(self) -> List[str]:
        units = 'G20' if self._scale != 1.0 else 'G21'
        distance = 'G90' if self._absolute else 'G91'
        spindle = 'M3' if self.spindle else 'M5'
        return [f'[GC:G{self._motion_mode} G54 G17 {units} {distance} G94 G40 G49 G98 G50 '
                f'{spindle} M9 T0 F{self._feed:.0f} S{self.spindle:.0f}.]']

    # --- Helpers ---

    def _emit(self, line: str) -> None:
        self._out += line.encode('ascii') + b'\r\n'

    def _on(self, setting: int) -> bool:
        return self._number(setting) != 0

    def _number(self, setting: int) -> float:
        try:
            return float(self.settings.get(setting, '0'))
        except ValueError:
            return 0.0

    def _rotary(self, axis: str) -> bool:
        """A rotary axis is in degrees whatever the units ($376; seen on the
        firmware on a desk: G20 did not scale an A move)."""
        return axis in protocol.ROTARY_AXES and self._on(376)

    def _to_mm(self, axis: str, value: float) -> float:
        return value if self._rotary(axis) else value * self._scale

    def _last_target(self) -> Dict[str, float]:
        if self._check:
            return dict(self._check_target)
        if self._queue:
            return dict(self._queue[-1].target)
        return dict(self._motion.target if self._motion else self.position)

    def _rapid_rate(self) -> float:
        return min(self._number(110 + index) or 5000.0 for index in range(len(self.axes)))

    def _wired_with(self, pin: str) -> set:
        for group in self.shared_limits:
            if pin in group:
                return set(group)
        return {pin}

    def _inside_travel(self, target: Dict[str, float]) -> bool:
        """Soft limits: after homing, the table is from -travel to 0 on each axis."""
        if not (self._on(protocol.SETTING_SOFT_LIMITS) and self.homed):
            return True
        for index, axis in enumerate(self.axes):
            travel = self._number(130 + index)
            if travel > 0 and not (-travel - 1e-6 <= target[axis] <= 1e-6):
                return False
        return True


class SimTransport:
    """A simulated board behind the transport interface."""

    def __init__(self, sim: Optional[SimulatedGrbl] = None):
        self.sim = sim or SimulatedGrbl()
        self.name = 'simulator'
        self._open = False
        self._unplugged = False

    def open(self) -> None:
        if self._unplugged:
            raise TransportError('Could not open simulator: unplugged')
        self._open = True

    def close(self) -> None:
        self._open = False

    def unplug(self) -> None:
        """Pull the cable out: the next read or write fails."""
        self._unplugged = True

    def replug(self) -> None:
        """Put the cable back. The link has to be opened again."""
        self._unplugged = False

    def write(self, data: bytes) -> None:
        self._check()
        self.sim.feed(data)

    def read(self, timeout: float) -> bytes:
        deadline = time.monotonic() + timeout
        while True:
            self._check()
            data = self.sim.take_output()
            if data or time.monotonic() >= deadline:
                return data
            time.sleep(0.002)

    def _check(self) -> None:
        if self._unplugged:
            raise TransportError('Lost the connection on simulator: unplugged')
        if not self._open:
            raise TransportError('simulator is not open')


# The names the rig is given, and the pin each is wired to on this machine.
INPUT_PINS = {'x limit': 'X', 'z limit': 'Z', 'x/z limit': 'X', 'y limit': 'Y',
              'e-stop': 'E', 'probe': 'P'}


class SimRig(Rig):
    """The rig (``machine/rig.py``) for the simulated board: the same control
    surface the fake machine has, so the contract tests can drive both."""

    def __init__(self, sim: SimulatedGrbl, transport: SimTransport):
        self.sim = sim
        self.transport = transport

    def press(self, input_name: str) -> None:
        self.sim.press(self._pin(input_name))

    def release(self, input_name: str) -> None:
        self.sim.release(self._pin(input_name))

    def place_puck(self, top: Optional[float]) -> None:
        self.sim.puck = None if top is None else inches_to_mm(top)

    def drop_link(self) -> None:
        self.transport.unplug()
        self.sim.power_off()

    def restore_link(self) -> None:
        self.transport.replug()

    def fail_next(self, action: str, sentence: Optional[str] = None) -> None:
        self.sim.fail_next(action)

    def fail_program_at(self, line: int) -> None:
        self.sim.fail_line(line)

    def advance(self, seconds: float) -> None:
        time.sleep(seconds / self.sim.speed)

    @staticmethod
    def _pin(input_name: str) -> str:
        try:
            return INPUT_PINS[input_name.lower()]
        except KeyError:
            raise KeyError(f'This machine has no input called {input_name}') from None
