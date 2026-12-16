"""grblHAL's text protocol: lines parsed into typed records, and command builders.

Pure functions, no I/O. Written before the board was available, from grblHAL's
documented protocol: a line this module does not understand becomes ``Unknown``
and an unknown status field is kept in ``StatusReport.extra``. Nothing here
raises on input from the board.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union

# --- Real-time bytes: acted on at once, not queued, and never answered with ok ---

STATUS_QUERY = b'?'
FEED_HOLD = b'!'
CYCLE_START = b'~'
SOFT_RESET = b'\x18'
STOP = b'\x19'          # grblHAL's own: stop, without the restart a reset does
JOG_CANCEL = b'\x85'
SPINDLE_STOP = b'\x9e'  # turns the spindle off, and on again, while held (documented)

FEED_OVERRIDE = {'reset': b'\x90', '+10': b'\x91', '-10': b'\x92', '+1': b'\x93', '-1': b'\x94'}
SPINDLE_OVERRIDE = {'reset': b'\x99', '+10': b'\x9a', '-10': b'\x9b', '+1': b'\x9c', '-1': b'\x9d'}

# Axes that turn. grblHAL reports these in degrees whatever the unit setting.
ROTARY_AXES = ('A', 'B', 'C')

# Settings the bridge reads by number.
SETTING_REPORT_INCHES = 13
SETTING_SOFT_LIMITS = 20
SETTING_HARD_LIMITS = 21
SETTING_HOMING = 22
SETTING_MAX_SPINDLE = 30


# --- Records ---

@dataclass(frozen=True)
class Ok:
    """The line before was accepted."""


@dataclass(frozen=True)
class Error:
    """The line before was refused: ``error:N``."""
    code: int


@dataclass(frozen=True)
class Alarm:
    """``ALARM:N``: the machine has locked itself."""
    code: int


@dataclass(frozen=True)
class Welcome:
    """The line sent after a reset, e.g. ``GrblHAL 1.1f ['$' or '$HELP' for help]``."""
    text: str


@dataclass(frozen=True)
class Setting:
    """One line of ``$$``: ``$100=250.000``."""
    id: int
    value: str


@dataclass(frozen=True)
class Feedback:
    """A bracketed line, ``[TAG:value]``: build info, offsets, modal state, messages."""
    tag: str
    value: str


@dataclass(frozen=True)
class StatusReport:
    """The answer to ``?``. A field the report left out is None."""
    state: str
    substate: Optional[int] = None
    machine_position: Optional[Tuple[float, ...]] = None
    work_position: Optional[Tuple[float, ...]] = None
    work_offset: Optional[Tuple[float, ...]] = None
    feed: Optional[float] = None
    spindle_speed: Optional[float] = None
    pins: Optional[str] = None
    overrides: Optional[Tuple[int, ...]] = None
    homed: Optional[bool] = None
    line: Optional[int] = None                    # Ln: the line being carried out
    buffer: Optional[Tuple[int, ...]] = None      # Bf: planner blocks and bytes free
    extra: Dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Unknown:
    """A line the parser has no rule for. Kept so it can be shown and logged."""
    text: str


Record = Union[Ok, Error, Alarm, Welcome, Setting, Feedback, StatusReport, Unknown]


@dataclass(frozen=True)
class SettingInfo:
    """What a setting is, from ``$ES``."""
    id: int
    name: str
    unit: str = ''
    group: str = ''


# --- Parsing ---

def parse_line(line: str) -> Optional[Record]:
    """Parse one line from the board. None for an empty line."""
    text = line.strip()
    if not text:
        return None
    if text == 'ok':
        return Ok()
    if text.startswith('error:'):
        code = _to_int(text[6:])
        return Error(code) if code is not None else Unknown(text)
    if text.startswith('ALARM:'):
        code = _to_int(text[6:])
        return Alarm(code) if code is not None else Unknown(text)
    if text.startswith('<') and text.endswith('>'):
        return _parse_status(text[1:-1])
    if text.startswith('[') and text.endswith(']'):
        tag, _, value = text[1:-1].partition(':')
        return Feedback(tag.strip(), value)
    if text.startswith('$') and '=' in text:
        number, _, value = text[1:].partition('=')
        setting_id = _to_int(number)
        return Setting(setting_id, value.strip()) if setting_id is not None else Unknown(text)
    if text.lower().startswith('grbl'):
        return Welcome(text)
    return Unknown(text)


def _parse_status(inner: str) -> Record:
    parts = inner.split('|')
    state, _, sub = parts[0].partition(':')
    if not state:
        return Unknown(f'<{inner}>')
    values: Dict[str, object] = {'state': state, 'substate': _to_int(sub)}
    extra: Dict[str, str] = {}
    for part in parts[1:]:
        key, _, value = part.partition(':')
        parsed = _parse_status_field(key, value)
        if parsed is None:
            extra[key] = value
        else:
            values.update(parsed)
    return StatusReport(extra=extra, **values)


def _parse_status_field(key: str, value: str) -> Optional[Dict[str, object]]:
    """One ``Key:value`` field as StatusReport values, or None to keep it raw."""
    if key in ('MPos', 'WPos', 'WCO'):
        numbers = _to_floats(value)
        name = {'MPos': 'machine_position', 'WPos': 'work_position', 'WCO': 'work_offset'}[key]
        return {name: numbers} if numbers else None
    if key in ('FS', 'F'):
        numbers = _to_floats(value)
        if not numbers:
            return None
        parsed: Dict[str, object] = {'feed': numbers[0]}
        if len(numbers) > 1:
            parsed['spindle_speed'] = numbers[1]
        return parsed
    if key == 'Pn':
        return {'pins': value}
    if key == 'Ov':
        numbers = _to_floats(value)
        return {'overrides': tuple(int(n) for n in numbers)} if numbers else None
    if key == 'H':
        flag = _to_int(value.split(',')[0])
        return {'homed': bool(flag)} if flag is not None else None
    if key == 'Ln':
        number = _to_int(value)
        return {'line': number} if number is not None else None
    if key == 'Bf':
        numbers = _to_floats(value)
        return {'buffer': tuple(int(n) for n in numbers)} if numbers else None
    return None


def describe(record: Record) -> str:
    """How the parser read a line, in a few words. For the console and ``replay``."""
    if isinstance(record, Unknown):
        return '?? NOT UNDERSTOOD'
    if isinstance(record, StatusReport):
        known = [f'{name}={value}' for name, value in (
            ('sub', record.substate), ('pins', record.pins), ('homed', record.homed),
            ('line', record.line)) if value is not None]
        kept = [f'{key} kept as text' for key in record.extra]
        return f"status {record.state} " + ' '.join(known + kept)
    if isinstance(record, Feedback):
        return f'feedback {record.tag}'
    if isinstance(record, Setting):
        return f'setting {record.id}'
    if isinstance(record, (Error, Alarm)):
        return f'{type(record).__name__.lower()} {record.code}'
    return type(record).__name__.lower()


def parse_setting_info(value: str) -> Optional[SettingInfo]:
    """The value of a ``[SETTING:id|group|name|unit|…]`` line from ``$ES``."""
    parts = value.split('|')
    setting_id = _to_int(parts[0])
    if setting_id is None or len(parts) < 3:
        return None
    return SettingInfo(id=setting_id, group=parts[1], name=parts[2],
                       unit=parts[3] if len(parts) > 3 else '')


def parse_code_text(value: str) -> Optional[Tuple[int, str]]:
    """The value of an ``[ALARMCODE:n||text]`` or ``[ERRORCODE:n||text]`` line."""
    parts = value.split('|')
    code = _to_int(parts[0])
    if code is None:
        return None
    texts = [part for part in parts[1:] if part.strip()]
    return code, (texts[-1].strip() if texts else '')


def parse_axes(value: str) -> Optional[List[str]]:
    """The value of ``[AXS:4:XYZA]`` as axis letters."""
    letters = value.rpartition(':')[2].strip()
    return list(letters) if letters.isalpha() else None


def _to_int(text: str) -> Optional[int]:
    try:
        return int(text.strip())
    except ValueError:
        return None


def _to_floats(text: str) -> Tuple[float, ...]:
    try:
        return tuple(float(part) for part in text.split(','))
    except ValueError:
        return ()


# --- Command builders ---

def format_number(value: float) -> str:
    """A number as G-code writes it: up to 4 decimals, no trailing zeros."""
    text = f'{value:.4f}'.rstrip('0').rstrip('.')
    return '0' if text in ('', '-0') else text


def jog(axis: str, distance: float, feed: float) -> str:
    """A relative jog. Distance in millimetres (degrees for a rotary axis), feed per minute."""
    return f'$J=G91 G21 {axis.upper()}{format_number(distance)} F{format_number(feed)}'


def set_work_zero(axes: List[str]) -> str:
    """Make the current position zero on these axes, in the active work coordinates."""
    return 'G10 L20 P0 ' + ' '.join(f'{axis.upper()}0' for axis in axes)


def set_work_zero_at(position: Dict[str, float]) -> str:
    """Make this machine position zero, for each axis given (millimetres, or
    degrees), in the active work coordinates."""
    return 'G21 G10 L2 P0 ' + ' '.join(
        f'{axis.upper()}{format_number(value)}' for axis, value in position.items())


def machine_move(position: Dict[str, float]) -> str:
    """A rapid to this machine position, in millimetres. Units and absolute are
    said on the line, since a program may have left the board in inches."""
    return 'G21 G90 G53 G0 ' + ' '.join(
        f'{axis.upper()}{format_number(value)}' for axis, value in position.items())


def probe_down(z: float, feed: float) -> str:
    """Feed down to this **work** Z, in millimetres, stopping where the probe
    touches. The answer is ``[PRB:...]``. G38.3: no alarm if nothing is touched."""
    return f'G21 G90 G38.3 Z{format_number(z)} F{format_number(feed)}'


def probe_result(record: 'Record') -> Optional[Tuple[Tuple[float, ...], bool]]:
    """``[PRB:x,y,z,a:1]``: the machine position where the probe last touched, and
    whether it did. None for any other record."""
    if not isinstance(record, Feedback) or record.tag != 'PRB':
        return None
    position, _, touched = record.value.partition(':')
    return _to_floats(position), touched.strip() == '1'


def spindle_on(rpm: float) -> str:
    return f'M3 S{format_number(rpm)}'


SPINDLE_OFF = 'M5'
UNLOCK = '$X'
HOME = '$H'             # every axis; with an axis letter after it, that axis
CHECK_MODE = '$C'       # on, and off again; leaving it restarts the board
BUILD_INFO = '$I'
SETTINGS = '$$'
SETTING_DETAILS = '$ES'
ALARM_CODES = '$EA'
ERROR_CODES = '$EE'
OFFSETS = '$#'
MODAL_STATE = '$G'
