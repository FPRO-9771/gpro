"""The board passage: what belongs to this board and no other.

Its identity, its settings with their names and units, the saved known-good set,
and the recent traffic. All of it goes up through the contract as text that the
GPRO half shows and never interprets. Also here: the facts the mapper itself
reads from the board's settings (travel, top speeds, whether homing is on).

Pure, but for the known-good file: records in, values out.
"""
from collections import deque
from datetime import datetime
import json
from pathlib import Path
from typing import Deque, Dict, Iterable, List, Optional, Tuple

from machine.contract import BoardSetting
from machine.grbl import protocol
from machine.grbl.protocol import Feedback, Record, Setting, SettingInfo
from machine.mapper.profile import Profile
from machine.mapper.status import AXIS_LETTERS, Facts
from src.utils.units import mm_to_inches

LOG_LINES = 500

# Settings the mapper reads by number, beside those the CNC half names.
SETTING_PULL_OFF = 27
SETTING_MIN_SPINDLE = 31
SETTING_MAX_RATE = 110      # and the next for each axis after X
SETTING_MAX_TRAVEL = 130

# Where the known-good set of the real machine is kept, and committed.
KNOWN_GOOD_FILE = Path(__file__).resolve().parents[1] / 'known_good_settings.json'


class Traffic:
    """The recent lines to and from the board, for "Copy diagnostics"."""

    def __init__(self, lines: int = LOG_LINES):
        self._lines: Deque[str] = deque(maxlen=lines)
        self._last_status = ''

    def hear(self, direction: str, text: str) -> None:
        # A status request and an unchanged status report would fill the log
        if direction == '>' and text == '?':
            return
        if direction == '<' and text.startswith('<'):
            if text == self._last_status:
                return
            self._last_status = text
        self._lines.append(f'{datetime.now().strftime("%H:%M:%S.%f")[:-3]} {direction} {text}')

    def note(self, text: str) -> None:
        self.hear('#', text)

    def lines(self) -> List[str]:
        return list(self._lines)


# --- Reading what the board says of itself ---

def settings_from(records: Iterable[Record]) -> Dict[int, str]:
    """The answer to ``$$`` as numbers and values."""
    return {record.id: record.value for record in records if isinstance(record, Setting)}


def details_from(records: Iterable[Record]) -> Dict[int, SettingInfo]:
    """The answer to ``$ES``: each setting's name and unit."""
    details = {}
    for record in records:
        if isinstance(record, Feedback) and record.tag == 'SETTING':
            info = protocol.parse_setting_info(record.value)
            if info is not None:
                details[info.id] = info
    return details


def code_texts_from(records: Iterable[Record], tag: str) -> Dict[int, str]:
    """The answer to ``$EA`` (tag ALARMCODE) or ``$EE`` (ERRORCODE): the board's
    own words for each number."""
    texts = {}
    for record in records:
        if isinstance(record, Feedback) and record.tag == tag:
            parsed = protocol.parse_code_text(record.value)
            if parsed is not None:
                texts[parsed[0]] = parsed[1]
    return texts


def identity_from(records: Iterable[Record]) -> Tuple[str, Optional[str]]:
    """The answer to ``$I``: what the board calls itself, and its axis letters."""
    said = {record.tag: record.value for record in records if isinstance(record, Feedback)}
    firmware = said.get('FIRMWARE', 'grblHAL')
    version = said.get('VER', '').split(':')[0]
    board, driver = said.get('BOARD'), said.get('DRIVER')
    identity = ' '.join(part for part in (firmware, version) if part)
    if board:
        identity += f' on {board}' + (f' ({driver})' if driver else '')
    axes = protocol.parse_axes(said['AXS']) if 'AXS' in said else None
    return identity, ''.join(axes) if axes else None


def facts_from(settings: Dict[int, str], identity: str, axes: Optional[str],
               profile: Profile) -> Facts:
    """What the mapper needs to know of this board, from its settings."""

    def number(setting: int) -> float:
        try:
            return float(settings.get(setting, '0'))
        except ValueError:
            return 0.0

    def per_axis(first: int) -> Dict[str, float]:
        """A setting that has one number for each axis: mm, or degrees."""
        values = {}
        for letter in axes or profile.axes:
            if first + AXIS_LETTERS.index(letter) not in settings:
                continue
            value = number(first + AXIS_LETTERS.index(letter))
            values[letter.lower()] = value if letter in profile.rotary else mm_to_inches(value)
        return values

    return Facts(
        identity=identity, axes=axes,
        report_inches=number(protocol.SETTING_REPORT_INCHES) != 0,
        travel={name: value or None for name, value in per_axis(SETTING_MAX_TRAVEL).items()},
        top_speed={name: value for name, value in per_axis(SETTING_MAX_RATE).items() if value},
        spindle_max=number(protocol.SETTING_MAX_SPINDLE) or None,
        spindle_min=number(SETTING_MIN_SPINDLE) or None,
        homing_enabled=int(number(protocol.SETTING_HOMING)) & 1 == 1,
        pull_off_mm=number(SETTING_PULL_OFF) if SETTING_PULL_OFF in settings else 1.0,
    )


# --- The known-good set ---

class KnownGood:
    """The settings saved as right for this machine. With no path it is kept in
    memory only (a pretend machine must not write the real machine's file)."""

    def __init__(self, path: Optional[Path] = None):
        self.path = path
        self.settings: Optional[Dict[str, str]] = None
        if path is not None and path.exists():
            try:
                self.settings = json.loads(path.read_text()).get('settings')
            except (OSError, ValueError):
                self.settings = None

    def save(self, settings: Dict[int, str], identity: str) -> None:
        self.settings = {str(number): value for number, value in sorted(settings.items())}
        if self.path is not None:
            self.path.write_text(json.dumps({
                'saved': datetime.now().isoformat(timespec='seconds'),
                'board': identity, 'settings': self.settings}, indent=2) + '\n')

    def differs(self, number: int, value: str) -> bool:
        """Is this value other than the saved one. Nothing differs until a set
        has been saved."""
        if self.settings is None:
            return False
        return self.settings.get(str(number)) != value


def describe(settings: Dict[int, str], details: Dict[int, SettingInfo],
             known_good: KnownGood) -> List[BoardSetting]:
    """The settings as the contract passes them up."""
    described = []
    for number, value in sorted(settings.items()):
        info = details.get(number)
        described.append(BoardSetting(
            id=f'${number}', name=info.name if info else f'Setting {number}',
            unit=(info.unit or None) if info else None, value=value,
            differs=known_good.differs(number, value)))
    return described
