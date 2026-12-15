"""The checks every program passes before it is cut. This is the one list.

A program is read back to the moves it makes (gcode_reader.py) and every check
in CHECKS is run on them. The same list is run in both places a program can
be stopped:

- on the site, when a job is validated and before it can be downloaded
  (web/services/gcode_service.py, GCodeService.program_issues);
- in the agent, when a cut is about to start (machine/precut.py, called by
  every Machine's run_program).

To add a check: write a function here and add it to CHECKS. Nothing else
changes; both places run it. A check that needs a number (a depth, a speed)
takes it from ProgramLimits, and is skipped where that number is not known:
the site knows the stock and the shop's settings, the agent knows the machine
and where work zero is.

A fault says which line it is on and, where the reader was told what wrote
each line (the site tells it; see gcode_reader.read_program), what wrote it:
ProgramIssue.source, which the part screen shows as an operation and point. A
fault in several operations is said once for each. A fault that is not about
one operation (a speed the machine cannot run at) is said once and names none.

A message is written for someone looking at operations and points, not at
G-code, and says what is wrong, never where in the site to put it right: the
agent says it too, at the machine. Each check says what kind of thing it is
about (Check.about), and the site adds where to go from that.

Pure: no database, no machine.
"""
import math
from dataclasses import dataclass, replace
from typing import Callable, Dict, List, Optional, Tuple

from .gcode_reader import ARC, FEED, RAPID, Move, ProgramIssue, ProgramPath
from .units import mm_to_inches

# grblHAL refuses an arc (error 33) whose end is off its circle by more than
# 0.005 mm and also by more than 0.1% of the radius, or by more than 0.5 mm.
# Held to for every controller: an arc that does not close is a drawing that
# is wrong, whatever a controller makes of it
ARC_END_FREE = mm_to_inches(0.005)
ARC_END_LIMIT = mm_to_inches(0.5)
ARC_END_SHARE = 0.001

_TOLERANCE = 1e-6   # inches (or RPM, or inches a minute) past a limit that counts as past it

# What lies past each end of an axis of the table, lowest then highest
_EDGES = {
    'x': ('past the left edge of the table', 'past the right edge of the table'),
    'y': ('past the front edge of the table', 'past the back edge of the table'),
    'z': ('below the bottom of its travel', 'above the top of its travel'),
}
TABLE_TOLERANCE = 0.001  # inches


@dataclass(frozen=True)
class ProgramLimits:
    """
    The numbers the checks hold a program to. Z is measured as the program
    measures it: 0 at the surface of the stock, negative into it. A limit
    that is None is not known here, and its check is not made.
    """
    deepest_z: Optional[float] = None       # The lowest Z the tool may reach (negative)
    # How thick the stock is, where it is known: only to say it in the depth
    # check's message. deepest_z is the limit
    stock_thickness: Optional[float] = None
    rapid_floor: Optional[float] = None     # No rapid goes below this Z, or sideways under it
    spindle_range: Optional[Tuple[float, float]] = None  # Lowest and highest RPM
    max_feed: Optional[float] = None        # in/min
    max_height: Optional[float] = None      # Z travel: the most the tool may rise and fall in all
    # The table check. Both are in machine positions, per axis ('x', 'y', 'z'):
    # the edges of the table (lowest, highest), and where work zero is now.
    # Known only to a machine that has been homed
    table: Optional[Dict[str, Tuple[float, float]]] = None
    work_zero: Optional[Dict[str, float]] = None


# What kind of thing a check is about: where a fault it finds is put right
ABOUT_OPERATION = 'operation'    # In the operation it is found in: what was drawn
ABOUT_PARAMETERS = 'parameters'  # The material's cutting parameters for the tool
ABOUT_SETTINGS = 'settings'      # The shop's heights
ABOUT_MACHINE = 'machine'        # The machine, or where the stock is on it
ABOUT_PROGRAM = 'program'        # How the program was written: nothing a person drew


@dataclass(frozen=True)
class Check:
    """One check: its name, what it is for in a sentence, the function that
    makes it, and what kind of thing it is about (an ABOUT_ constant)."""
    name: str
    purpose: str
    find: Callable[[ProgramPath, ProgramLimits], List[ProgramIssue]]
    about: str = ABOUT_OPERATION


def inches(value: float) -> str:
    """A length as it is said in a message: 0.375", 0.06"."""
    return f"{value:.4f}".rstrip('0').rstrip('.') + '"'


def arc_end_off(start: Tuple[float, float], end: Tuple[float, float],
                centre: Tuple[float, float]) -> float:
    """How far an arc's end is off its circle: the difference between the
    distances of its two ends from its centre."""
    return abs(math.dist(end[:2], centre) - math.dist(start[:2], centre))


def arc_closes(off: float, radius: float) -> bool:
    """Whether an arc that far off its circle is near enough (grblHAL's rule)."""
    return not (off > ARC_END_FREE and (off > ARC_END_LIMIT or off > ARC_END_SHARE * radius))


def _once(
    faults: List[Tuple[Move, str]],
    worst: Optional[Callable[[Move], float]] = None,
    by_operation: bool = True
) -> List[ProgramIssue]:
    """
    One issue for a fault found on many moves, with how many more lines have it
    (ProgramIssue.more).

    Args:
        faults: Each move with the fault, and what to say of it
        worst: Which move to report: the one this is lowest for. Without it,
            the first
        by_operation: One issue for each source the moves have (each
            operation and point), in the order they are first found. False
            for a fault that is not about one operation: one issue, naming
            none. Moves with no source are one group either way

    Returns:
        The issues: none if there are no faults
    """
    groups: Dict[object, List[Tuple[Move, str]]] = {}
    for fault in faults:
        groups.setdefault(fault[0].source if by_operation else None, []).append(fault)
    issues = []
    for source, group in groups.items():
        move, message = min(group, key=lambda fault: worst(fault[0])) if worst else group[0]
        more = len({other.line for other, _ in group}) - 1
        issues.append(ProgramIssue(move.line, move.text, message, source, more=more))
    return issues


def _cuts(path: ProgramPath) -> List[Move]:
    return [move for move in path.moves if move.kind in (FEED, ARC)]


# --- The checks ---

def _readable(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    return list(path.issues)


def _arcs_close(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    issues = []
    seen = set()
    for move in path.moves:
        if move.kind != ARC:
            continue
        off = arc_end_off(move.start, move.end, move.centre)
        if not arc_closes(off, move.radius):
            message = (f"This arc's centre is not the same distance from both its ends "
                       f"(out by {inches(off)}). Check the centre and the two points")
            # The same arc on every pass is said once, for each operation it is in
            if (move.source, message) not in seen:
                seen.add((move.source, message))
                issues.append(ProgramIssue(move.line, move.text, message, move.source,
                                           place=move.end[:2]))
    return issues


def _feeds_set(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    return _once([(move, "A cutting move with no feed set")
                  for move in _cuts(path) if not move.feed])


def _spindle_on(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    return _once([(move, "A cut with the spindle off")
                  for move in _cuts(path) if not move.spindle])


def _spindle_speed(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.spindle_range is None:
        return []
    lowest, highest = limits.spindle_range
    return _once([
        (move, f"The spindle speed is {move.spindle:g} RPM. The machine runs from "
               f"{lowest:g} to {highest:g}")
        for move in _cuts(path)
        if move.spindle and not lowest - _TOLERANCE <= move.spindle <= highest + _TOLERANCE],
        by_operation=False)  # The speed is the material's and the tool's, not an operation's


def _feed_limit(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.max_feed is None:
        return []
    return _once([
        (move, f"The feed is {move.feed:g} inches a minute. The machine's top speed is "
               f"{limits.max_feed:g}")
        for move in _cuts(path) if (move.feed or 0) > limits.max_feed + _TOLERANCE],
        by_operation=False)  # So is the feed


def _depth(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.deepest_z is None:
        return []
    allowed = f"The most allowed is {inches(-limits.deepest_z)}"
    if limits.stock_thickness is not None:
        allowed = (f"The stock is {inches(limits.stock_thickness)} thick, and "
                   f"{inches(-limits.deepest_z - limits.stock_thickness)} below it is the "
                   f"most allowed")
    return _once([
        (move, f"This cut goes {inches(-move.end[2])} deep. {allowed}")
        for move in path.moves if move.end[2] < limits.deepest_z - _TOLERANCE],
        worst=lambda move: move.end[2])


def _rapids(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.rapid_floor is None:
        return []
    faults = []
    for move in path.moves:
        if move.kind != RAPID or not move.length:
            continue
        low = min(move.start[2], move.end[2])
        sideways = math.hypot(move.end[0] - move.start[0], move.end[1] - move.start[1])
        # Straight up out of a hole is how a tool leaves one
        straight_up = sideways <= _TOLERANCE and move.end[2] > move.start[2]
        if low < limits.rapid_floor - _TOLERANCE and not straight_up:
            faults.append((move, f"A rapid at Z {low:.4f}: rapids must stay at or above "
                                 f"{limits.rapid_floor:.4f}"))
    return _once(faults)


def _z_travel(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    extent = path.extent()
    if limits.max_height is None or extent is None:
        return []
    height = extent[1][2] - extent[0][2]
    if height <= limits.max_height + _TOLERANCE:
        return []
    return [ProgramIssue(0, 'the whole program',
                         f"The tool rises and falls {inches(height)} in all. The machine's Z "
                         f"travel is {inches(limits.max_height)}")]


def _on_the_table(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    """The whole program, placed at the work zero the machine has now, must lie
    inside the table. The edge passed by the most is the one named."""
    extent = path.extent()
    if limits.table is None or limits.work_zero is None or extent is None:
        return []
    worst = (TABLE_TOLERANCE, None)
    for index, (axis, (below, above)) in enumerate(_EDGES.items()):
        if axis not in limits.table or axis not in limits.work_zero:
            continue
        low, high = limits.table[axis]
        zero = limits.work_zero[axis]
        for past, where in ((low - (zero + extent[0][index]), below),
                            ((zero + extent[1][index]) - high, above)):
            if past > worst[0]:
                worst = (past, where)
    if worst[1] is None:
        return []
    return [ProgramIssue(
        0, 'the whole program',
        f"This cut would go {worst[0]:.2f} inches {worst[1]}. Move the stock or work zero")]


# The one list. Every program passes all of these before it is downloaded,
# and again before it is cut. In the order their faults are reported.
CHECKS: Tuple[Check, ...] = (
    Check('readable', "Every line can be read and uses only codes the controller is known "
                      "to take", _readable, ABOUT_PROGRAM),
    Check('arcs close', "Every arc ends on its own circle", _arcs_close),
    Check('feeds set', "Every cut has a feed", _feeds_set, ABOUT_PROGRAM),
    Check('spindle on', "The spindle is turning for every cut", _spindle_on, ABOUT_PROGRAM),
    Check('spindle speed', "Every spindle speed is one the machine can run at", _spindle_speed,
          ABOUT_PARAMETERS),
    Check('feed', "No feed is above the machine's top speed", _feed_limit, ABOUT_PARAMETERS),
    Check('depth', "Nothing goes deeper than the stock and its allowance", _depth),
    Check('rapids', "No rapid goes down to below the rapid clearance, or sideways under it",
          _rapids, ABOUT_PROGRAM),
    Check('z travel', "The program's range of Z fits the machine's Z travel", _z_travel,
          ABOUT_SETTINGS),
    Check('on the table', "From this work zero, the whole program stays on the table",
          _on_the_table, ABOUT_MACHINE),
)


def check_program(path: ProgramPath, limits: ProgramLimits = ProgramLimits()) -> List[ProgramIssue]:
    """
    Run every check in CHECKS on a program.

    Args:
        path: The program, read (see gcode_reader.read_program)
        limits: The numbers known here. A check whose number is None is skipped

    Returns:
        Every fault found, in the order of CHECKS, each with the name of its
        check and what it is about. Empty when the program may be cut
    """
    return [replace(issue, check=check.name, about=check.about)
            for check in CHECKS for issue in check.find(path, limits)]
