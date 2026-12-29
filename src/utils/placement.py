"""Turn a finished program to suit how the stock lies on the machine.

A part is described, drawn and planned with X along it. A tube that lies along
the machine's Y needs the same cuts turned a quarter turn (plans/tubes.md):

    Along X                             Along Y
    Y                                   Y
    ^  +-----------------+              ^  +---+
    |  | far edge        | end          |  |   | end
    |  | near edge       |              |  |   |
    +--+-----------------+--> X         |  +---+
                                        +---------> X
                                       far   near edge

It is a turn, never a swap of X and Y: a swap would cut the mirror image.
Turning the moves, rather than the operations they come from, keeps the tool's
path exactly the same: lead-ins, feeds, and hexagons, which the engine only
cuts point-up.
"""
import re
from typing import List

from .gcode_format import format_coordinate

_MOVE = re.compile(r'G0[0-3]\b')
_SWAPPED = re.compile(r'\b([YJ]-?[\d.]+) ([XI]-?[\d.]+)')
_WORD = re.compile(r'\b([XYIJ])(-?\d+(?:\.\d+)?)')


def turn_to_y(lines: List[str], width: float) -> List[str]:
    """
    G-code for stock along X, turned to lie along Y with its corner still at
    X0 Y0 and the stock in +X and +Y.

    A place (x, y) becomes (width - y, x). A relative move or an arc's I and J
    only turn: (x, y) becomes (-y, x). Each word can be turned by itself, so
    moves that leave out an axis need no special care. A turn doesn't change
    which way an arc goes.

    Args:
        lines: Whole program parts that start and end in absolute mode (G90)
        width: How far the stock is across, in inches
    """
    width = round(width, 4)  # As finely as places are written
    relative = False

    def turn(word: re.Match) -> str:
        letter, value = word[1], float(word[2])
        if letter in 'XI':
            return f"{'Y' if letter == 'X' else 'J'}{word[2]}"
        turned = -value if letter == 'J' or relative else width - value
        # Adding 0 turns -0.0 into 0.0
        return f"{'X' if letter == 'Y' else 'I'}{format_coordinate(turned + 0.0)}"

    turned_lines = []
    for line in lines:
        if line in ('G90', 'G91'):
            relative = line == 'G91'
        # Only moves: a subroutine call holds a file path, which may look like a place
        if _MOVE.match(line):
            line = _SWAPPED.sub(r'\2 \1', _WORD.sub(turn, line))    # X before Y, as usual
        turned_lines.append(line)
    return turned_lines
