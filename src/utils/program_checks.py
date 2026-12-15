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

Pure: no database, no machine.
"""
import math
from dataclasses import dataclass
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
    rapid_floor: Optional[float] = None     # No rapid goes below this Z, or sideways under it
    spindle_range: Optional[Tuple[float, float]] = None  # Lowest and highest RPM
    max_feed: Optional[float] = None        # in/min
    max_height: Optional[float] = None      # Z travel: the most the tool may rise and fall in all
    # The table check. Both are in machine positions, per axis ('x', 'y', 'z'):
    # the edges of the table (lowest, highest), and where work zero is now.
    # Known only to a machine that has been homed
    table: Optional[Dict[str, Tuple[float, float]]] = None
    work_zero: Optional[Dict[str, float]] = None


@dataclass(frozen=True)
class Check:
    """One check: its name, what it is for in a sentence, and the function that makes it."""
    name: str
    purpose: str
    find: Callable[[ProgramPath, ProgramLimits], List[ProgramIssue]]


def _once(
    faults: List[Tuple[Move, str]],
    worst: Optional[Callable[[Move], float]] = None,
    by_operation: bool = True
) -> List[ProgramIssue]:
    """
    One issue for a fault found on many moves, saying how many more lines have it.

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
        if more > 0:
            message += f", and on {more} more line{'s' if more > 1 else ''}"
        issues.append(ProgramIssue(move.line, move.text, message, source))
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
        off = abs(math.hypot(move.end[0] - move.centre[0], move.end[1] - move.centre[1])
                  - move.radius)
        if off > ARC_END_FREE and (off > ARC_END_LIMIT or off > ARC_END_SHARE * move.radius):
            message = (f"An arc ends {off:.4f} inches off its circle: its centre is not the "
                       f"same distance from both its ends")
            # The same arc on every pass is said once, for each operation it is in
            if (move.source, message) not in seen:
                seen.add((move.source, message))
                issues.append(ProgramIssue(move.line, move.text, message, move.source))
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
        (move, f"Spindle speed {move.spindle:g} is outside the machine's range "
               f"({lowest:g} to {highest:g} RPM)")
        for move in _cuts(path)
        if move.spindle and not lowest - _TOLERANCE <= move.spindle <= highest + _TOLERANCE],
        by_operation=False)  # The speed is the material's and the tool's, not an operation's


def _feed_limit(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.max_feed is None:
        return []
    return _once([
        (move, f"Feed {move.feed:g} is above the machine's top speed "
               f"({limits.max_feed:g} inches a minute)")
        for move in _cuts(path) if (move.feed or 0) > limits.max_feed + _TOLERANCE],
        by_operation=False)  # So is the feed


def _depth(path: ProgramPath, limits: ProgramLimits) -> List[ProgramIssue]:
    if limits.deepest_z is None:
        return []
    return _once([
        (move, f"Z goes to {move.end[2]:.4f}, deeper than the stock and its allowance "
               f"({limits.deepest_z:.4f})")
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
                         f"The tool rises and falls {height:.3f} inches in all, more than the "
                         f"machine's Z travel ({limits.max_height:g})")]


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
                      "to take", _readable),
    Check('arcs close', "Every arc ends on its own circle", _arcs_close),
    Check('feeds set', "Every cut has a feed", _feeds_set),
    Check('spindle on', "The spindle is turning for every cut", _spindle_on),
    Check('spindle speed', "Every spindle speed is one the machine can run at", _spindle_speed),
    Check('feed', "No feed is above the machine's top speed", _feed_limit),
    Check('depth', "Nothing goes deeper than the stock and its allowance", _depth),
    Check('rapids', "No rapid goes down to below the rapid clearance, or sideways under it",
          _rapids),
    Check('z travel', "The program's range of Z fits the machine's Z travel", _z_travel),
    Check('on the table', "From this work zero, the whole program stays on the table",
          _on_the_table),
)


def check_program(path: ProgramPath, limits: ProgramLimits = ProgramLimits()) -> List[ProgramIssue]:
    """
    Run every check in CHECKS on a program.

    Args:
        path: The program, read (see gcode_reader.read_program)
        limits: The numbers known here. A check whose number is None is skipped

    Returns:
        Every fault found, in the order of CHECKS. Empty when the program may be cut
    """
    return [issue for check in CHECKS for issue in check.find(path, limits)]
