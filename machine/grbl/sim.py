"""A simulated grblHAL controller, for building and testing without the machine.

**This is a guess.** It was written from grblHAL's documented protocol before the
real board was wired in. Where the real PicoBOB differs, change the simulator to
match and record the difference in ``plans/machine-control/hardware.md``.

It answers lines and real-time bytes, moves its position over time, and has
switches a test (or the command line's ``--sim``) can press: ``press('X')``,
``press('E')`` for the E-stop, ``press('P')`` for the probe.
"""
from dataclasses import dataclass
import math
import re
import threading
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from machine.grbl import protocol
from machine.grbl.errors import TransportError
from src.utils.units import inches_to_mm

MM_PER_INCH = inches_to_mm(1.0)
WELCOME = "GrblHAL 1.1f ['$' or '$HELP' for help]"
PIN_ORDER = 'XYZABCPDHRSE'
HOMING_SECONDS = 2.0

# (value, group, name, unit). A fresh board: soft limits, hard limits and homing off.
DEFAULT_SETTINGS: Dict[int, Tuple[str, str, str, str]] = {
    5: ('0', 'Limits', 'Invert limit inputs', 'mask'),
    10: ('511', 'General', 'Status report options', 'mask'),
    13: ('0', 'General', 'Report in inches', 'boolean'),
    20: ('0', 'Limits', 'Soft limits enable', 'boolean'),
    21: ('0', 'Limits', 'Hard limits enable', 'mask'),
    22: ('0', 'Homing', 'Homing cycle', 'mask'),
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
}

ERROR_TEXT = {
    3: "Grbl '$' system command was not recognized or supported.",
    5: 'Homing cycle failure. Homing is not enabled via settings.',
    8: "Grbl '$' command cannot be used unless Grbl is IDLE.",
    9: 'G-code commands are locked out during alarm or jog state.',
    15: 'Jog target exceeds machine travel. Jog command has been ignored.',
    20: 'Unsupported or invalid g-code command found in block.',
    22: 'Feed rate has not yet been set or is undefined.',
    79: 'Emergency stop is active. (The simulator made this code up.)',
}
ALARM_TEXT = {
    1: 'Hard limit has been triggered. Machine position is likely lost due to sudden halt. '
       'Re-homing is highly recommended.',
    2: 'Soft limit alarm. G-code motion target exceeds machine travel. Machine position retained.',
    3: 'Reset while in motion. Machine position is likely lost due to sudden halt. '
       'Re-homing is highly recommended.',
    10: 'EStop asserted. Clear and reset.',
}

_WORD = re.compile(r'([A-Z])\s*(-?\d*\.?\d+)')
_ACCEPTED_G = {0, 1, 4, 10, 17, 20, 21, 40, 49, 53, 54, 80, 90, 91, 94}
_ACCEPTED_M = {2, 3, 4, 5, 8, 9, 30}
_STATE_FOR = {'jog': 'Jog', 'run': 'Run', 'home': 'Home', 'dwell': 'Run'}


@dataclass
class _Motion:
    kind: str                       # jog, run, home or dwell
    start: Dict[str, float]
    target: Dict[str, float]
    duration: float                 # simulated seconds
    feed: float                     # mm per minute
    started: float = 0.0
    reply: Optional[str] = None     # sent when the motion finishes


class SimulatedGrbl:
    """The controller. Feed it bytes; take its output."""

    def __init__(self, axes: str = 'XYZA', settings: Optional[Dict[int, str]] = None,
                 shared_limits: Sequence[Sequence[str]] = (('X', 'Z'),), speed: float = 1.0,
                 board: str = 'PicoBOB', clock: Callable[[], float] = time.monotonic):
        self.axes = list(axes)
        self.board = board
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
        self.homed = False
        self.spindle = 0.0
        self.lines: List[str] = []                               # every line received
        self._motion: Optional[_Motion] = None
        self._queue: List[_Motion] = []
        self._held = False
        self._reports = 0
        self._scale, self._absolute, self._motion_mode, self._feed = 1.0, True, 0, 0.0
        # With homing on, grblHAL powers up locked until it is homed or unlocked
        self.state = 'Alarm' if self._on(protocol.SETTING_HOMING) else 'Idle'

    # --- For tests and the command line ---

    def press(self, pin: str) -> None:
        """Press a limit switch ('X', 'Y', 'Z'), the E-stop ('E') or the probe ('P')."""
        with self._lock:
            self._advance()
            pin = pin.upper()
            self.pressed |= self._wired_with(pin)
            if pin == 'E':
                self._alarm(10)
            elif pin != 'P' and self._on(protocol.SETTING_HARD_LIMITS) and self.state != 'Alarm':
                self._alarm(1)

    def release(self, pin: str) -> None:
        with self._lock:
            self.pressed -= self._wired_with(pin.upper())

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
                    self._emit(self._status())
                elif byte == protocol.FEED_HOLD:
                    self._feed_hold()
                elif byte == protocol.CYCLE_START:
                    self._resume()
                elif byte == protocol.SOFT_RESET:
                    self._reset()
                elif byte == protocol.JOG_CANCEL:
                    if self.state == 'Jog':
                        self._halt('Idle')
                elif value >= 0x80:
                    pass                                    # overrides: accepted, not simulated
                elif byte in (b'\n', b'\r'):
                    if self._line:
                        text = self._line.decode('ascii', 'replace')
                        self._line.clear()
                        self.lines.append(text)
                        self._handle_line(text.strip().upper())
                else:
                    self._line += byte

    # --- Time ---

    def _now(self) -> float:
        return self._clock() * self.speed

    def _advance(self) -> None:
        """Finish any motion whose time is up, and start the next one queued."""
        while self._motion and not self._held:
            motion = self._motion
            end = motion.started + motion.duration
            if self._now() < end:
                return
            self.position = dict(motion.target)
            self._motion = None
            if motion.kind == 'home':
                self.homed = True
            if motion.reply:
                self._emit(motion.reply)
            if self._queue:
                self._begin(self._queue.pop(0), end)
            else:
                self.state = 'Idle'

    def _current_position(self) -> Dict[str, float]:
        motion = self._motion
        if not motion or self._held or motion.duration <= 0:
            return dict(motion.start) if motion and self._held else dict(self.position)
        fraction = min(1.0, max(0.0, (self._now() - motion.started) / motion.duration))
        return {axis: motion.start[axis] + (motion.target[axis] - motion.start[axis]) * fraction
                for axis in self.axes}

    def _begin(self, motion: _Motion, at: float) -> None:
        motion.start = dict(self.position)
        motion.started = at
        self._motion = motion
        self.state = _STATE_FOR[motion.kind]

    def _move(self, kind: str, target: Dict[str, float], feed: float,
              reply: Optional[str] = None, seconds: Optional[float] = None) -> None:
        last = self._queue[-1].target if self._queue else (
            self._motion.target if self._motion else self.position)
        distance = math.sqrt(sum((target[axis] - last[axis]) ** 2 for axis in self.axes))
        duration = seconds if seconds is not None else (distance / feed * 60.0 if feed > 0 else 0.0)
        motion = _Motion(kind, dict(last), dict(target), duration, feed, reply=reply)
        if self._motion:
            self._queue.append(motion)
        else:
            self._begin(motion, self._now())

    def _halt(self, state: str) -> None:
        """Stop where it is and drop everything queued."""
        self.position = self._current_position()
        self._motion, self._queue, self._held = None, [], False
        self.state = state

    # --- Real-time commands ---

    def _feed_hold(self) -> None:
        if self.state == 'Jog':
            self._halt('Idle')
        elif self.state == 'Run' and self._motion:
            motion = self._motion
            here = self._current_position()
            left = max(0.0, motion.started + motion.duration - self._now())
            self._motion = _Motion(motion.kind, here, motion.target, left, motion.feed,
                                   reply=motion.reply)
            self.position = here
            self._held = True
            self.state = 'Hold'

    def _resume(self) -> None:
        if self.state == 'Hold' and self._motion:
            self._held = False
            self._motion.started = self._now()
            self.state = _STATE_FOR[self._motion.kind]

    def _reset(self) -> None:
        moving = self._motion is not None and not self._held
        was_alarm = self.state == 'Alarm'
        self._halt('Idle')
        self._line.clear()
        self.spindle = 0.0
        self._reports = 0
        self._scale, self._absolute, self._motion_mode, self._feed = 1.0, True, 0, 0.0
        self._emit('')
        self._emit(WELCOME)
        if 'E' in self.pressed:
            self._alarm(10)
        elif moving:
            self._alarm(3)
        elif was_alarm:
            self.state = 'Alarm'
            self._emit("[MSG:'$H'|'$X' to unlock]")

    def _alarm(self, code: int) -> None:
        self._halt('Alarm')
        self.spindle = 0.0
        if code != 2:
            self.homed = False
        self._emit(f'ALARM:{code}')

    # --- Lines ---

    def _handle_line(self, text: str) -> None:
        if not text:
            self._emit('ok')
        elif text.startswith('$'):
            self._system(text)
        else:
            self._gcode(text)

    def _system(self, text: str) -> None:
        if text.startswith('$J='):
            return self._jog(text[3:])
        assignment = re.fullmatch(r'\$(\d+)=(.+)', text)
        if assignment:
            if self.state not in ('Idle', 'Alarm'):
                return self._emit('error:8')
            self.settings[int(assignment.group(1))] = assignment.group(2).strip()
            return self._emit('ok')
        reports = {
            '$I': self._build_info, '$$': self._settings_report, '$#': self._offsets,
            '$G': self._modal, '$ES': self._setting_details,
            '$EA': lambda: [f'[ALARMCODE:{c}||{t}]' for c, t in sorted(ALARM_TEXT.items())],
            '$EE': lambda: [f'[ERRORCODE:{c}||{t}]' for c, t in sorted(ERROR_TEXT.items())],
        }
        if text in reports:
            for line in reports[text]():
                self._emit(line)
            return self._emit('ok')
        if text == '$X':
            if 'E' in self.pressed:
                return self._emit('error:79')
            if self.state == 'Alarm':
                self.state = 'Idle'
                self._emit('[MSG:Caution: Unlocked]')
            return self._emit('ok')
        if text == '$H':
            return self._home()
        self._emit('error:3')

    def _home(self) -> None:
        if not self._on(protocol.SETTING_HOMING):
            return self._emit('error:5')
        if 'E' in self.pressed:
            return self._emit('error:79')
        if self.state not in ('Idle', 'Alarm'):
            return self._emit('error:8')
        pull_off = self._number(27)
        target = dict(self.position)
        for axis in self.axes:
            if axis not in protocol.ROTARY_AXES:
                target[axis] = -pull_off
        self._move('home', target, 0.0, reply='ok', seconds=HOMING_SECONDS)

    def _jog(self, text: str) -> None:
        if self.state == 'Alarm':
            return self._emit('error:9')
        if self.state not in ('Idle', 'Jog'):
            return self._emit('error:8')
        words = _WORD.findall(text)
        codes = {int(float(value)) for letter, value in words if letter == 'G'}
        scale = MM_PER_INCH if 20 in codes else 1.0
        feed = next((float(value) * scale for letter, value in words if letter == 'F'), 0.0)
        if feed <= 0:
            return self._emit('error:22')
        start = self._queue[-1].target if self._queue else (
            self._motion.target if self._motion else self.position)
        target = dict(start)
        for letter, value in words:
            if letter in self.axes:
                amount = float(value) * (1.0 if letter in protocol.ROTARY_AXES else scale)
                if 53 in codes:
                    target[letter] = amount
                elif 90 in codes:
                    target[letter] = amount + self.work_offset[letter]
                else:
                    target[letter] = start[letter] + amount
        if not self._inside_travel(target):
            return self._emit('error:15')
        self._move('jog', target, feed)
        self._emit('ok')

    def _gcode(self, text: str) -> None:
        if self.state in ('Alarm', 'Jog'):
            return self._emit('error:9')
        words = _WORD.findall(text)
        if _WORD.sub('', text).strip():
            return self._emit('error:20')
        g_codes = [int(float(value)) for letter, value in words if letter == 'G']
        m_codes = [int(float(value)) for letter, value in words if letter == 'M']
        if set(g_codes) - _ACCEPTED_G or set(m_codes) - _ACCEPTED_M:
            return self._emit('error:20')
        values = {letter: float(value) for letter, value in words if letter not in 'GM'}

        if 20 in g_codes:
            self._scale = MM_PER_INCH
        if 21 in g_codes:
            self._scale = 1.0
        if 90 in g_codes:
            self._absolute = True
        if 91 in g_codes:
            self._absolute = False
        for mode in (0, 1):
            if mode in g_codes:
                self._motion_mode = mode
        if 'F' in values:
            self._feed = values['F'] * self._scale
        if 3 in m_codes or 4 in m_codes:
            self.spindle = values.get('S', self.spindle)
        elif 'S' in values and self.spindle:
            self.spindle = values['S']
        if 5 in m_codes or 30 in m_codes or 2 in m_codes:
            self.spindle = 0.0

        axis_words = {letter: value for letter, value in values.items() if letter in self.axes}
        if 4 in g_codes:
            # grblHAL is believed to read P as seconds: to verify on the board
            return self._move('dwell', self._last_target(), 0.0, reply='ok',
                              seconds=values.get('P', 0.0))
        if 10 in g_codes:
            here = self._current_position()
            for letter, value in axis_words.items():
                self.work_offset[letter] = here[letter] - self._to_mm(letter, value)
            return self._emit('ok')
        if axis_words:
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
            feed = self._feed if self._motion_mode == 1 else self._rapid_rate()
            if feed <= 0:
                return self._emit('error:22')
            if not self._inside_travel(target):
                return self._alarm(2)
            self._move('run', target, feed)
        self._emit('ok')

    # --- Reports ---

    def _status(self) -> str:
        here = self._current_position()
        inches = self._on(protocol.SETTING_REPORT_INCHES)

        def shown(axis: str, value: float) -> str:
            if inches and axis not in protocol.ROTARY_AXES:
                return f'{value / MM_PER_INCH:.4f}'
            return f'{value:.3f}'

        moving = self._motion is not None and not self._held
        feed = self._motion.feed if moving else 0.0
        state = 'Hold:0' if self.state == 'Hold' else self.state
        fields = [state, 'MPos:' + ','.join(shown(a, here[a]) for a in self.axes),
                  'Bf:100,1023', f'FS:{feed / (MM_PER_INCH if inches else 1):.0f},{self.spindle:.0f}']
        if self.pressed:
            fields.append('Pn:' + ''.join(pin for pin in PIN_ORDER if pin in self.pressed))
        # Like grbl, the work offset and overrides come only now and then
        if self._reports % 10 == 0:
            fields.append('WCO:' + ','.join(shown(a, self.work_offset[a]) for a in self.axes))
        elif self._reports % 10 == 1:
            fields.append('Ov:100,100,100')
        self._reports += 1
        return '<' + '|'.join(fields) + '>'

    def _build_info(self) -> List[str]:
        return ['[VER:1.1f.20260101:]', '[OPT:VNMSL,100,1024,%d,0]' % len(self.axes),
                f'[AXS:{len(self.axes)}:{"".join(self.axes)}]',
                '[NEWOPT:ENUMS,RT+,HOME,ES,SED]', '[FIRMWARE:grblHAL]',
                '[NVS STORAGE:*FLASH]', '[DRIVER:RP2040]', '[DRIVER VERSION:260101]',
                f'[BOARD:{self.board}]']

    def _settings_report(self) -> List[str]:
        return [f'${number}={self.settings[number]}' for number in sorted(self.settings)]

    def _setting_details(self) -> List[str]:
        return [f'[SETTING:{number}|{group}|{name}|{unit}|6|###0.000||]'
                for number, (_, group, name, unit) in sorted(DEFAULT_SETTINGS.items())]

    def _offsets(self) -> List[str]:
        zeros = ','.join('0.000' for _ in self.axes)
        g54 = ','.join(f'{self.work_offset[a]:.3f}' for a in self.axes)
        return ([f'[G54:{g54}]'] + [f'[G{n}:{zeros}]' for n in (55, 56, 57, 58, 59, 28, 30, 92)]
                + ['[TLO:0.000]', f'[PRB:{zeros}:0]'])

    def _modal(self) -> List[str]:
        units = 'G20' if self._scale != 1.0 else 'G21'
        distance = 'G90' if self._absolute else 'G91'
        spindle = 'M3' if self.spindle else 'M5'
        return [f'[GC:G{self._motion_mode} G54 G17 {units} {distance} G94 {spindle} M9 T0 '
                f'F{self._feed:.0f} S{self.spindle:.0f}]']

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

    def _to_mm(self, axis: str, value: float) -> float:
        return value if axis in protocol.ROTARY_AXES else value * self._scale

    def _last_target(self) -> Dict[str, float]:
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
