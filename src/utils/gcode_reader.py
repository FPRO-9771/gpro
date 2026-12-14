"""Reading G-code back: the path a program traces.

The engine writes programs; this follows one, line by line, and gives back the
moves it makes, with feeds and times. Pure: text in, moves out.

It is used for:

- the proof that two dialects of one job trace the same path (compare_paths);
- the check of a program before it is sent to a machine (ProgramPath.issues):
  every code is one the dialect's controller is known to take, and every arc
  ends on its circle by grblHAL's own rule;
- the check of a program against what the stock and the machine allow
  (check_limits): how deep it goes, where its rapids go, the spindle, the
  feeds, how tall it is;
- comparing a recorded run with what was expected (machine/compare.py);
- the time a program takes and the space it covers.

It reads what the engine writes and a little more: G0 to G4, G17, G20, G21,
G90, G91, G94, M2, M3, M5, M30, and for Mach3 the M98 call of a subroutine
file with its L count. X, Y and Z only: the engine writes no other axis.
Anything else is reported as an issue and passed over.
"""
import math
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from ..constants import DIALECT_GRBLHAL, DIALECT_MACH3
from .gcode_format import dwell_seconds
from .units import mm_to_inches

Point = Tuple[float, float, float]

RAPID = 'rapid'
FEED = 'feed'
ARC = 'arc'
DWELL = 'dwell'

# Rapids are as fast as the machine goes, which the program does not say. A
# caller that knows the machine's top speed gives it instead
DEFAULT_RAPID_RATE = 100.0  # in/min

# The codes a controller is known to take, by dialect. A program that uses
# any other is not sent. grblHAL's list starts as the codes the engine writes
# that grblHAL documents; bring-up corrects it to what the board was seen to
# accept (plans/machine-control/10-proving-gcode.md).
_GRBLHAL_CODES = {'G': {0, 1, 2, 3, 4, 17, 20, 21, 90, 91, 94}, 'M': {2, 3, 5, 30}}
ACCEPTED_CODES = {
    DIALECT_GRBLHAL: _GRBLHAL_CODES,
    DIALECT_MACH3: {'G': _GRBLHAL_CODES['G'], 'M': _GRBLHAL_CODES['M'] | {98, 99}},
}
ACCEPTED_LETTERS = 'GMXYZIJFSP'

# grblHAL refuses an arc (error 33) whose end is off its circle by more than
# 0.005 mm and also by more than 0.1% of the radius, or by more than 0.5 mm
ARC_END_FREE = mm_to_inches(0.005)
ARC_END_LIMIT = mm_to_inches(0.5)
ARC_END_SHARE = 0.001

_WORD = re.compile(r'([A-Z])\s*([-+]?(?:\d+\.?\d*|\.\d+))')
_SUBROUTINE_CALL = re.compile(r'^M98\s*\(-.*?(\d+)\.NC\)\s*L(\d+)$')
_SAME_PLACE = 1e-9   # inches: an arc that ends where it starts is a full circle
_MOTION = {0: RAPID, 1: FEED, 2: ARC, 3: ARC}


@dataclass(frozen=True)
class Move:
    """One thing the machine does: a rapid, a cut in a straight line, an arc or a wait."""
    kind: str                      # RAPID, FEED, ARC or DWELL
    start: Point
    end: Point
    line: int                      # The line of the main program it comes from, from 1
    feed: Optional[float] = None   # in/min, for FEED and ARC
    centre: Optional[Tuple[float, float]] = None  # For ARC
    clockwise: bool = False        # For ARC
    dwell: float = 0.0             # Seconds the wait is meant to last, for DWELL
    spindle: float = 0.0           # RPM the spindle is turning at; 0 when off

    @property
    def radius(self) -> float:
        return math.hypot(self.start[0] - self.centre[0], self.start[1] - self.centre[1])

    @property
    def sweep(self) -> float:
        """The angle an arc turns through, in radians. A full circle is 2π."""
        if self.kind != ARC:
            return 0.0
        if math.hypot(self.end[0] - self.start[0], self.end[1] - self.start[1]) < _SAME_PLACE:
            return 2 * math.pi
        begin = math.atan2(self.start[1] - self.centre[1], self.start[0] - self.centre[0])
        finish = math.atan2(self.end[1] - self.centre[1], self.end[0] - self.centre[0])
        turned = (begin - finish) if self.clockwise else (finish - begin)
        return turned % (2 * math.pi)

    @property
    def length(self) -> float:
        """Distance travelled, in inches."""
        rise = self.end[2] - self.start[2]
        if self.kind == ARC:
            return math.hypot(self.radius * self.sweep, rise)
        return math.dist(self.start, self.end)

    def seconds(self, rapid_rate: float = DEFAULT_RAPID_RATE) -> float:
        """How long it takes at the speed programmed, with no allowance for speeding up and slowing."""
        if self.kind == DWELL:
            return self.dwell
        rate = rapid_rate if self.kind == RAPID else self.feed
        return self.length / rate * 60 if rate else 0.0

    def point_at(self, share: float) -> Point:
        """Where the tool is after this share (0 to 1) of the move."""
        z = self.start[2] + (self.end[2] - self.start[2]) * share
        if self.kind != ARC:
            return (self.start[0] + (self.end[0] - self.start[0]) * share,
                    self.start[1] + (self.end[1] - self.start[1]) * share, z)
        begin = math.atan2(self.start[1] - self.centre[1], self.start[0] - self.centre[0])
        angle = begin + self.sweep * share * (-1 if self.clockwise else 1)
        end_radius = math.hypot(self.end[0] - self.centre[0], self.end[1] - self.centre[1])
        radius = self.radius + (end_radius - self.radius) * share
        return (self.centre[0] + radius * math.cos(angle),
                self.centre[1] + radius * math.sin(angle), z)

    def points(self, chord_error: float = 0.0002) -> List[Point]:
        """
        The move as points joined by straight lines, from its start to its
        end. An arc is cut into enough pieces that none strays from it by
        more than `chord_error`.
        """
        if self.kind != ARC or self.radius <= chord_error:
            return [self.start, self.end]
        step = 2 * math.acos(1 - chord_error / self.radius)
        pieces = max(2, math.ceil(self.sweep / step))
        return [self.point_at(piece / pieces) for piece in range(pieces)] + [self.end]


@dataclass(frozen=True)
class ProgramIssue:
    """Something in a program that must not go to a machine as it is."""
    line: int      # Line of the main program, from 1
    text: str      # The line itself (of the subroutine, if it is in one)
    message: str

    def __str__(self) -> str:
        return f"Line {self.line} ({self.text}): {self.message}"


@dataclass
class ProgramPath:
    """What a program does: its moves in order, and anything wrong with it."""
    dialect: str
    moves: List[Move] = field(default_factory=list)
    issues: List[ProgramIssue] = field(default_factory=list)
    line_count: int = 0

    def seconds(self, rapid_rate: float = DEFAULT_RAPID_RATE) -> float:
        """How long the program takes, as an estimate (see Move.seconds)."""
        return sum(move.seconds(rapid_rate) for move in self.moves)

    def extent(self) -> Optional[Tuple[Point, Point]]:
        """The lowest and highest X, Y and Z the tool reaches, from where the program starts."""
        points = [point for move in self.moves for point in move.points()]
        if not points:
            return None
        return (tuple(min(point[axis] for point in points) for axis in range(3)),
                tuple(max(point[axis] for point in points) for axis in range(3)))

    @property
    def end(self) -> Optional[Point]:
        """Where the tool is when the program ends."""
        return self.moves[-1].end if self.moves else None


class _Reader:
    """The state of a controller as it reads a program."""

    def __init__(self, dialect: str, subroutines: Dict[int, str], start: Point):
        self.dialect = dialect
        self.subroutines = {int(number): content for number, content in subroutines.items()}
        self.path = ProgramPath(dialect=dialect)
        self.position = tuple(float(value) for value in start)
        self.relative = False
        self.scale = 1.0           # Inches per unit of the program
        self.motion: Optional[int] = None
        self.feed: Optional[float] = None
        self.speed = 0.0           # The last S word
        self.spindle = 0.0         # RPM it is turning at
        self.spindle_just_started = False
        self.ended = False

    def issue(self, line: int, text: str, message: str) -> None:
        self.path.issues.append(ProgramIssue(line, text, message))

    def read(self, gcode: str, call_line: Optional[int] = None) -> None:
        """Follow one file. In a subroutine every move belongs to the line that called it."""
        for index, raw in enumerate(gcode.splitlines(), start=1):
            text = raw.strip().upper()
            if text == '%':
                break
            if text:
                if self.read_line(text, call_line or index):
                    break
            if self.ended:
                break

    def read_line(self, text: str, line: int) -> bool:
        """Carry out one line. True if it ends the file it is in."""
        call = _SUBROUTINE_CALL.match(text)
        if call and self.dialect == DIALECT_MACH3:
            self.spindle_just_started = False
            number, repeats = int(call.group(1)), int(call.group(2))
            if number not in self.subroutines:
                self.issue(line, text, f"There is no subroutine {number}")
                return False
            for _ in range(repeats):
                self.read(self.subroutines[number], call_line=line)
            return False

        left_over = _WORD.sub('', text).strip()
        if left_over:
            self.issue(line, text, f'"{left_over}" cannot be read')
        words: Dict[str, float] = {}
        codes = {'G': [], 'M': []}
        for letter, number in _WORD.findall(text):
            if letter not in ACCEPTED_LETTERS:
                self.issue(line, text, f"The word {letter} is not one this controller is known to take")
            elif letter in codes:
                code = float(number)
                if code not in ACCEPTED_CODES[self.dialect][letter]:
                    self.issue(line, text,
                               f"{letter}{number} is not a code this controller is known to take")
                else:
                    codes[letter].append(int(code))
            else:
                words[letter] = float(number)

        was_spindle_start = self.spindle_just_started
        self.spindle_just_started = False
        for code in codes['G']:
            if code in (20, 21):
                self.scale = 1.0 if code == 20 else mm_to_inches(1.0)
            elif code in (90, 91):
                self.relative = code == 91
            elif code in _MOTION:
                self.motion = code
        if 'F' in words:
            self.feed = words['F'] * self.scale
        if 'S' in words:
            self.speed = words['S']
            if self.spindle:
                self.spindle = self.speed

        ends_file = False
        for code in codes['M']:
            if code == 3:
                self.spindle = self.speed
                self.spindle_just_started = True
            elif code == 5:
                self.spindle = 0.0
            elif code == 99:
                ends_file = True
            elif code in (2, 30):
                self.ended = True

        if 4 in codes['G']:
            if 'P' not in words:
                self.issue(line, text, "A dwell with no P word")
            else:
                self.path.moves.append(Move(
                    DWELL, self.position, self.position, line, spindle=self.spindle,
                    dwell=dwell_seconds(words['P'], self.dialect, is_warmup=was_spindle_start)))
        elif any(axis in words for axis in 'XYZIJ'):
            self.move(words, text, line)
        return ends_file

    def move(self, words: Dict[str, float], text: str, line: int) -> None:
        if self.motion is None:
            self.issue(line, text, "A move before any of G0, G1, G2 or G3")
            return
        start = self.position
        end = tuple(
            words[axis] * self.scale + (start[index] if self.relative else 0)
            if axis in words else start[index]
            for index, axis in enumerate('XYZ'))
        kind = _MOTION[self.motion]
        feed = centre = None
        if kind != RAPID:
            feed = self.feed
            if not feed:
                self.issue(line, text, "A cutting move with no feed set")
        if kind == ARC:
            if 'I' not in words and 'J' not in words:
                self.issue(line, text, "An arc with no I or J word")
                return
            centre = (start[0] + words.get('I', 0.0) * self.scale,
                      start[1] + words.get('J', 0.0) * self.scale)
        move = Move(kind, start, end, line, feed=feed, centre=centre,
                    clockwise=self.motion == 2, spindle=self.spindle)
        if kind == ARC:
            off = abs(math.hypot(end[0] - centre[0], end[1] - centre[1]) - move.radius)
            if off > ARC_END_FREE and (off > ARC_END_LIMIT or off > ARC_END_SHARE * move.radius):
                self.issue(line, text,
                           f"An arc ends {off:.4f} inches off its circle (its centre is not the "
                           f"same distance from both its ends); grblHAL would refuse it")
        self.path.moves.append(move)
        self.position = end


def read_program(
    gcode: str,
    dialect: str = DIALECT_MACH3,
    subroutines: Optional[Dict] = None,
    start: Point = (0.0, 0.0, 0.0)
) -> ProgramPath:
    """
    Follow a program and give back what it does.

    Args:
        gcode: The main program
        dialect: The dialect it is written in
        subroutines: For Mach3: each subroutine file's content by its number
        start: Where the tool is when the program starts (X, Y, Z)

    Returns:
        ProgramPath: the moves in order, and the issues found
    """
    reader = _Reader(dialect, subroutines or {}, start)
    reader.read(gcode)
    reader.path.line_count = len(gcode.splitlines())
    return reader.path


def compare_paths(expected: ProgramPath, other: ProgramPath, tolerance: float = 1e-6) -> List[str]:
    """
    Whether two programs trace the same path: the same moves in the same
    order, point for point, at the same feeds, with waits of the same
    length and the spindle at the same speed.

    Args:
        expected: The path that is trusted
        other: The path to hold against it
        tolerance: How far apart two numbers may be and still be the same

    Returns:
        A sentence for each difference; empty when the paths are the same
    """
    def near(a, b) -> bool:
        if a is None or b is None:
            return a is b
        if isinstance(a, tuple):
            return all(abs(x - y) <= tolerance for x, y in zip(a, b))
        return abs(a - b) <= tolerance

    differences = []
    if len(expected.moves) != len(other.moves):
        differences.append(
            f"{len(expected.moves)} moves were expected and there are {len(other.moves)}")
    for index, (want, got) in enumerate(zip(expected.moves, other.moves), start=1):
        where = f"Move {index} (line {want.line} of the expected program, line {got.line} of the other)"
        if want.kind != got.kind:
            differences.append(f"{where}: a {want.kind} was expected, not a {got.kind}")
            continue
        for name in ('start', 'end', 'centre', 'feed', 'dwell', 'spindle'):
            if not near(getattr(want, name), getattr(got, name)):
                differences.append(
                    f"{where}: {name} is {getattr(got, name)}, expected {getattr(want, name)}")
        if want.kind == ARC and want.clockwise != got.clockwise:
            differences.append(f"{where}: the arc turns the other way")
    return differences


@dataclass(frozen=True)
class ProgramLimits:
    """
    What a program may do, from the stock and the machine. Z is measured as
    the program measures it: 0 at the surface of the stock, negative into it.
    A limit that is None is not checked.
    """
    deepest_z: Optional[float] = None       # The lowest Z the tool may reach (negative)
    rapid_floor: Optional[float] = None     # No rapid goes below this Z, or sideways under it
    spindle_range: Optional[Tuple[float, float]] = None  # Lowest and highest RPM
    max_feed: Optional[float] = None        # in/min
    max_height: Optional[float] = None      # Z travel: the most the tool may rise and fall in all


def check_limits(path: ProgramPath, limits: ProgramLimits, tolerance: float = 1e-6) -> List[ProgramIssue]:
    """
    Whether a program stays inside what the stock and the machine allow.
    These are things a controller does not look at: it would carry each of
    them out.

    - Depth: no move goes below `deepest_z`.
    - Rapids: no rapid goes down to below `rapid_floor`, or moves sideways
      under it. A rapid straight up from below it (out of a hole) is fine.
    - Spindle: it is turning for every cut, at a speed in `spindle_range`.
    - Feeds: none above `max_feed`.
    - Height: the program's whole range of Z fits in `max_height`.

    Args:
        path: The program, read (see read_program)
        limits: What is allowed
        tolerance: How far past a limit counts as past it

    Returns:
        One issue for each kind of fault, at the first line it is found on
        (for depth, the deepest), saying how many more lines have it
    """
    found: Dict[str, List] = {}

    def fault(kind: str, move: Move, message: str) -> None:
        found.setdefault(kind, []).append((move, message))

    for move in path.moves:
        low = min(move.start[2], move.end[2])
        if limits.deepest_z is not None and move.end[2] < limits.deepest_z - tolerance:
            fault('depth', move,
                  f"Z goes to {move.end[2]:.4f}, deeper than the stock and its allowance "
                  f"({limits.deepest_z:.4f})")
        if move.kind == RAPID and limits.rapid_floor is not None and move.length:
            sideways = math.hypot(move.end[0] - move.start[0], move.end[1] - move.start[1])
            straight_up = sideways <= tolerance and move.end[2] > move.start[2]
            if low < limits.rapid_floor - tolerance and not straight_up:
                fault('rapid', move,
                      f"A rapid at Z {low:.4f}: rapids must stay at or above "
                      f"{limits.rapid_floor:.4f}")
        if move.kind in (FEED, ARC):
            if not move.spindle:
                fault('spindle off', move, "A cut with the spindle off")
            elif limits.spindle_range is not None and not (
                    limits.spindle_range[0] - tolerance <= move.spindle
                    <= limits.spindle_range[1] + tolerance):
                fault('spindle speed', move,
                      f"Spindle speed {move.spindle:g} is outside the machine's range "
                      f"({limits.spindle_range[0]:g} to {limits.spindle_range[1]:g} RPM)")
            if limits.max_feed is not None and (move.feed or 0) > limits.max_feed + tolerance:
                fault('feed', move,
                      f"Feed {move.feed:g} is above the machine's top speed "
                      f"({limits.max_feed:g} inches a minute)")

    issues = []
    for kind, faults in found.items():
        # The first line with the fault; for depth, the line that goes deepest
        move, message = min(faults, key=lambda fault: fault[0].end[2]) if kind == 'depth' else faults[0]
        more = len({other.line for other, _ in faults}) - 1
        if more > 0:
            message += f", and on {more} more line{'s' if more > 1 else ''}"
        issues.append(ProgramIssue(move.line, _describe(move), message))

    extent = path.extent()
    if limits.max_height is not None and extent is not None:
        height = extent[1][2] - extent[0][2]
        if height > limits.max_height + tolerance:
            issues.append(ProgramIssue(
                0, 'the whole program',
                f"The tool rises and falls {height:.3f} inches in all, more than the "
                f"machine's Z travel ({limits.max_height:g})"))
    return sorted(issues, key=lambda issue: issue.line)


def _describe(move: Move) -> str:
    """A move in a few words, for an issue: the program's own text is not kept."""
    if move.kind == DWELL:
        return 'a wait'
    name = {RAPID: 'rapid', FEED: 'cut', ARC: 'arc'}[move.kind]
    return f"{name} to X{move.end[0]:.4f} Y{move.end[1]:.4f} Z{move.end[2]:.4f}"
