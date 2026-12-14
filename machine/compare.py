"""Comparing a recorded run with the program that was run.

    python -m machine compare job.run.jsonl job.nc [--svg job.svg]

``python -m machine run`` writes a run file: the contract's status, many times
while the program runs. This reads the program with GPRO's G-code reader
(``src/utils/gcode_reader.py``) to get the path expected, and checks the run
against it:

- every recorded position lies on the expected path;
- the path was followed in order and none of it was passed over, judged by
  time: no stretch took less time than its feeds and waits allow;
- the tool never went deeper than the program says;
- no feed reported was above the feed programmed (judged only where the path
  passes once: not on the way down a hole it comes straight back up);
- it ended where the program ends, finished, with the spindle off and no
  problem reported on the way.

And draws both, one over the other, as an SVG.

Above the line: it reads statuses, so it works the same on a run from the fake
machine, the simulated board or the real one. Positions arrive a few times a
second, so "on the path" is the strong check (a sample off the path is a real
fault), and what happened between two samples is only known by how long it took.
"""
import argparse
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from src.utils.gcode_reader import DWELL, RAPID, Point, ProgramPath, read_program
from src.utils.program_checks import check_program

TOLERANCE = 0.002         # inches a sample may be from the path
FEED_MARGIN = 1.05        # a reported feed may be this much above the programmed one
FEED_LEAD = 0.2           # seconds by which a reported feed may run ahead of the position
# How much less time than programmed a stretch may take before it counts as
# passed over: a share of it, plus the uncertainty in when a sample was taken
TIME_SHARE = 0.15
TIME_JITTER = 0.25        # seconds of the machine's time
CLOCK_JITTER = 0.1        # seconds of the recording computer's time


@dataclass(frozen=True)
class Sample:
    """One status from a run file, as far as the comparison needs it."""
    t: float                  # Seconds of the machine's time since the run started
    position: Point
    feed: float
    line: int
    state: str
    outcome: Optional[str]
    problem: Optional[str]
    spindle_on: bool
    feed_override: int


@dataclass
class Run:
    """A run file."""
    program: str
    dialect: str
    speed: float              # How many times faster than life the machine ran
    start: Point
    top_speed: float          # in/min: the fastest a rapid can be
    samples: List[Sample]


@dataclass
class Comparison:
    """What comparing a run with its program found."""
    expected: ProgramPath
    run: Run
    faults: List[str] = field(default_factory=list)   # Each means the run was not as programmed
    notes: List[str] = field(default_factory=list)    # Worth knowing; not faults
    # For each sample: how far along the expected path it was found (inches), or None if off it
    along: List[Optional[float]] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.faults


def load_run(path: Path) -> Run:
    """Read a run file written by ``python -m machine run``."""
    records = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    header = records[0]['run']
    before = header['before']
    speed = float(header.get('speed') or 1.0)
    samples = []
    for record in records[1:]:
        status = record['status']
        program = status.get('program') or {}
        samples.append(Sample(
            t=record['t'] * speed,
            position=_xyz(status['position']),
            feed=status.get('feed') or 0.0,
            line=program.get('line_reached', 0),
            state=status['state'],
            outcome=program.get('outcome'),
            problem=(status.get('problem') or {}).get('sentence'),
            spindle_on=(status.get('spindle') or {}).get('on', False),
            feed_override=(status.get('overrides') or {}).get('feed', 100),
        ))
    top_speeds = [value for axis, value in before['capabilities']['top_speed'].items()
                  if axis in 'xyz']
    return Run(program=header['program'], dialect=header['dialect'], speed=speed,
               start=_xyz(before['position']), top_speed=max(top_speeds), samples=samples)


def _xyz(position: Dict[str, float]) -> Point:
    return tuple(position.get(axis, 0.0) for axis in 'xyz')


class _Track:
    """The expected path laid out as one line of points, to find samples on."""

    def __init__(self, path: ProgramPath):
        self.moves = path.moves
        self.points = [move.points() for move in path.moves]
        # How far along the whole path each move starts
        self.starts = []
        total = 0.0
        for move in path.moves:
            self.starts.append(total)
            total += move.length
        self.length = total

    def find(self, point: Point, move_index: int, along: float,
             tolerance: float) -> Optional[Tuple[int, float]]:
        """
        The first place at or after (move_index, along) where the path
        passes within tolerance of a point: the move, and the distance along
        that move. None if it never does.

        Position alone decides. The line the machine reports is not used:
        on grblHAL's firmware it runs a little ahead of the tool.
        """
        for index in range(move_index, len(self.moves)):
            distance, at = self._nearest(
                index, point, along if index == move_index else 0.0, tolerance)
            if distance <= tolerance:
                return index, at
        return None

    def passes_again_soon(self, point: Point, move_index: int, tolerance: float) -> bool:
        """
        Does one of the next few moves pass this place too: the way back up
        a drilled hole, the way back along a path. There, which move the
        tool is on cannot be told from where it is.
        """
        return any(self._nearest(index, point, 0.0)[0] <= tolerance
                   for index in range(move_index + 1, min(move_index + 4, len(self.moves)))
                   if self.moves[index].length)

    def nearest_anywhere(self, point: Point) -> float:
        return min((self._nearest(index, point, 0.0)[0] for index in range(len(self.moves))),
                   default=float('inf'))

    def _nearest(self, index: int, point: Point, not_before: float,
                 near_enough: float = 0.0) -> Tuple[float, float]:
        """
        How close move `index` comes to a point at or after `not_before`
        along it, and where. The first place that is `near_enough` is taken
        (a full circle ends where it starts: the tool is at its start first).
        """
        points = self.points[index]
        best = (float('inf'), 0.0)
        travelled = 0.0
        for a, b in zip(points, points[1:]):
            step = _distance(a, b)
            share = 0.0
            if step > 0:
                share = sum((p - s) * (e - s) for p, s, e in zip(point, a, b)) / step ** 2
                share = min(1.0, max(0.0, share))
            # Never behind where the tool has already been
            share = max(share, min(1.0, (not_before - travelled) / step)) if step > 0 else 0.0
            if travelled + step >= not_before - 1e-9:
                nearest = tuple(s + (e - s) * share for s, e in zip(a, b))
                distance = _distance(point, nearest)
                if distance < best[0]:
                    best = (distance, travelled + step * share)
                if distance <= near_enough:
                    break
            travelled += step
        return best

    def seconds_between(self, begin: Tuple[int, float], finish: Tuple[int, float],
                        rapid_rate: float) -> Tuple[float, float]:
        """The least time the program allows between two places on the path,
        and how much of that is waiting."""
        total = waiting = 0.0
        for index in range(begin[0], finish[0] + 1):
            move = self.moves[index]
            if move.kind == DWELL:
                # A wait is over once the tool has left it
                if begin[0] < index < finish[0] or (index == begin[0] != finish[0]):
                    total += move.dwell
                    waiting += move.dwell
                continue
            length = move.length
            if not length:
                continue
            from_share = begin[1] / length if index == begin[0] else 0.0
            to_share = finish[1] / length if index == finish[0] else 1.0
            total += move.seconds(rapid_rate) * max(0.0, to_share - from_share)
        return total, waiting


def _distance(a: Point, b: Point) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5


def compare(run: Run, gcode: str, tolerance: float = TOLERANCE) -> Comparison:
    """
    Check a run against the program that was run.

    Args:
        run: The run file (see load_run)
        gcode: The program's text
        tolerance: How far a recorded position may be from the path, in inches

    Returns:
        Comparison: its faults are empty when the run was as programmed
    """
    expected = read_program(gcode, run.dialect, start=run.start)
    result = Comparison(expected=expected, run=run)
    for issue in check_program(expected):
        result.faults.append(f'The program itself: {issue}')
    if not expected.moves:
        result.faults.append('The program makes no moves')
        return result
    if not run.samples:
        result.faults.append('The run file has no statuses after its first line')
        return result

    track = _Track(expected)
    _check_path(result, track, tolerance)
    _check_depth(result, tolerance)
    _check_end(result, tolerance)
    return result


def _check_path(result: Comparison, track: _Track, tolerance: float) -> None:
    """On the path, in order, nothing passed over, no feed too high."""
    run = result.run
    place = (0, 0.0)
    last: Optional[Tuple[Sample, Tuple[int, float]]] = None
    off_path = too_fast = hurried = 0
    widest_gap = (0.0, 0, 0)
    seen_feeds: Dict[float, float] = {}

    for sample in run.samples:
        found = track.find(sample.position, place[0], place[1], tolerance)
        if found is None:
            result.along.append(None)
            off_path += 1
            if off_path <= 5:
                away = track.nearest_anywhere(sample.position)
                result.faults.append(
                    f'At {sample.t:.1f} s (line {sample.line}) the tool was at '
                    f'{_place(sample.position)}, {away:.4f} inches from the nearest part of '
                    f'the path' + (' still to come' if away <= tolerance else ''))
            continue
        move = track.moves[found[0]]
        result.along.append(track.starts[found[0]] + found[1])

        if last is not None:
            before, was = last
            least, waiting = track.seconds_between(was, found, run.top_speed)
            took = sample.t - before.t
            allowed = TIME_SHARE * least + TIME_JITTER + CLOCK_JITTER * run.speed
            if sample.feed_override == before.feed_override == 100 and took + allowed < least:
                hurried += 1
                if hurried <= 5:
                    wait = f', {waiting:g} s of it waiting' if waiting else ''
                    result.faults.append(
                        f'Lines {track.moves[was[0]].line} to {move.line} take at least '
                        f'{least:.1f} s as programmed{wait}, and took {took:.1f} s: some of '
                        f'the path was passed over, or a wait was cut short')
            gap = result.along[-1] - (track.starts[was[0]] + was[1])
            if gap > widest_gap[0]:
                widest_gap = (gap, track.moves[was[0]].line, move.line)

        # The feed a board reports runs a little ahead of the position it reports
        # (seen on grblHAL's firmware), so near the ends of a move it may be the
        # next move's feed
        margin = max(tolerance, sample.feed / 60 * FEED_LEAD)
        inside = move.length and margin < found[1] < move.length - margin
        if (move.kind != RAPID and move.feed and inside
                and not track.passes_again_soon(sample.position, found[0], tolerance)):
            seen_feeds[move.feed] = max(seen_feeds.get(move.feed, 0.0), sample.feed)
            limit = move.feed * FEED_MARGIN * sample.feed_override / 100 + 0.5
            if sample.feed > limit:
                too_fast += 1
                if too_fast <= 5:
                    result.faults.append(
                        f'At {sample.t:.1f} s (line {move.line}) the feed reported was '
                        f'{sample.feed:g}; the program says {move.feed:g}')
        # A tool that has not moved on (it is waiting) keeps the time it arrived
        arrived = last is not None and result.along[-1] - (
            track.starts[last[1][0]] + last[1][1]) < 1e-4
        place, last = found, ((last[0] if arrived else sample), found)

    for count, what in ((off_path, 'positions off the path'), (too_fast, 'feeds too high'),
                        (hurried, 'stretches that took too little time')):
        if count > 5:
            result.faults.append(f'...and {count - 5} more {what}')
    result.notes.append(
        f'{len(run.samples)} statuses over {run.samples[-1].t:.0f} s; the program is '
        f'{track.length:.1f} inches of travel and at least '
        f'{result.expected.seconds(run.top_speed):.0f} s')
    if widest_gap[0]:
        result.notes.append(
            f'The longest stretch between two statuses was {widest_gap[0]:.2f} inches '
            f'(lines {widest_gap[1]} to {widest_gap[2]}): what the tool did there is '
            f'known only by how long it took')
    for feed in sorted(seen_feeds):
        result.notes.append(f'Programmed feed {feed:g}: up to {seen_feeds[feed]:g} reported')


def _check_depth(result: Comparison, tolerance: float) -> None:
    lowest_expected = result.expected.extent()[0][2]
    lowest_seen = min(sample.position[2] for sample in result.run.samples)
    if lowest_seen < lowest_expected - tolerance:
        result.faults.append(
            f'The tool went to Z {lowest_seen:.4f}; the program goes no deeper than '
            f'{lowest_expected:.4f}')
    elif lowest_seen > lowest_expected + tolerance:
        result.notes.append(
            f'The deepest status was at Z {lowest_seen:.4f}; the program goes to '
            f'{lowest_expected:.4f}. The tool was not caught at the bottom, which is usual '
            f'for a drilled hole and not for a cut')
    else:
        result.notes.append(f'Deepest Z {lowest_seen:.4f}, as programmed ({lowest_expected:.4f})')


def _check_end(result: Comparison, tolerance: float) -> None:
    samples = result.run.samples
    final = samples[-1]
    problems = []
    for sample in samples:
        if sample.problem and sample.problem not in problems:
            problems.append(sample.problem)
            result.faults.append(f'At {sample.t:.1f} s the machine reported: {sample.problem}')
    if final.outcome != 'finished':
        result.faults.append(f'The program did not finish: it {final.outcome or "never started"}')
    end = result.expected.end
    if _distance(final.position, end) > tolerance:
        result.faults.append(
            f'It ended at {_place(final.position)}; the program ends at {_place(end)}')
    if final.spindle_on and not result.expected.moves[-1].spindle:
        result.faults.append('The spindle was still on at the end')


def _place(point: Point) -> str:
    return f'X{point[0]:.4f} Y{point[1]:.4f} Z{point[2]:.4f}'


# --- The drawing ---

def draw(result: Comparison, width: int = 900) -> str:
    """
    The expected path and the recorded one, as an SVG: from above, and below
    that the depth along the path. Grey is the program (rapids dashed), blue
    is what was recorded, red is a recorded position off the path.
    """
    moves = result.expected.moves
    samples = result.run.samples
    xs = [p[0] for move in moves for p in move.points()] + [s.position[0] for s in samples]
    ys = [p[1] for move in moves for p in move.points()] + [s.position[1] for s in samples]
    zs = [p[2] for move in moves for p in move.points()] + [s.position[2] for s in samples]
    margin = 20
    span_x, span_y = (max(xs) - min(xs)) or 1.0, (max(ys) - min(ys)) or 1.0
    scale = (width - 2 * margin) / span_x
    top_height = span_y * scale + 2 * margin
    depth_height = 160

    def above(point: Point) -> str:
        return (f'{margin + (point[0] - min(xs)) * scale:.1f},'
                f'{margin + (max(ys) - point[1]) * scale:.1f}')

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{top_height + depth_height:.0f}" font-family="sans-serif" font-size="11">',
        '<rect width="100%" height="100%" fill="white"/>',
    ]
    for move in moves:
        if move.kind == DWELL or not move.length:
            continue
        dashes = ' stroke-dasharray="4 3"' if move.kind == RAPID else ''
        colour = '#bbb' if move.kind == RAPID else '#555'
        parts.append(f'<polyline fill="none" stroke="{colour}" stroke-width="1.5"{dashes} '
                     f'points="{" ".join(above(p) for p in move.points())}"/>')
    parts.append('<polyline fill="none" stroke="#1f77b4" stroke-width="0.6" opacity="0.6" '
                 f'points="{" ".join(above(s.position) for s in samples)}"/>')
    for sample, along in zip(samples, result.along):
        colour, radius = ('#1f77b4', 1.5) if along is not None else ('#d62728', 4)
        x, y = above(sample.position).split(',')
        parts.append(f'<circle cx="{x}" cy="{y}" r="{radius}" fill="{colour}"/>')

    # Depth along the path: the program's Z as a line, each status found on it as a dot
    total = sum(move.length for move in moves) or 1.0
    span_z = (max(zs) - min(zs)) or 1.0
    base = top_height + margin

    def side(along: float, z: float) -> str:
        return (f'{margin + along / total * (width - 2 * margin):.1f},'
                f'{base + (max(zs) - z) / span_z * (depth_height - 2 * margin):.1f}')

    profile, travelled = [], 0.0
    for move in moves:
        if move.length:
            pieces = move.points()
            profile += [side(travelled + move.length * index / (len(pieces) - 1), point[2])
                        for index, point in enumerate(pieces)]
            travelled += move.length
    parts.append(f'<polyline fill="none" stroke="#555" stroke-width="1" '
                 f'points="{" ".join(profile)}"/>')
    for sample, along in zip(samples, result.along):
        if along is not None:
            x, y = side(along, sample.position[2]).split(',')
            parts.append(f'<circle cx="{x}" cy="{y}" r="1.5" fill="#1f77b4"/>')
    verdict = 'as programmed' if result.passed else f'{len(result.faults)} faults'
    parts.append(f'<text x="{margin}" y="14">{result.run.program}: {verdict}. '
                 f'Grey: the program (rapids dashed). Blue: recorded. Red: off the path.</text>')
    parts.append(f'<text x="{margin}" y="{base - 6:.0f}">Depth along the path '
                 f'(Z {min(zs):.3f} to {max(zs):.3f})</text>')
    parts.append('</svg>')
    return '\n'.join(parts)


# --- The command ---

def add_command(commands) -> None:
    """Add ``compare`` to the command line's commands."""
    parser = commands.add_parser(
        'compare', help='Check a run file against the program that was run. Needs no machine.')
    parser.add_argument('run_file')
    parser.add_argument('program')
    parser.add_argument('--svg', help='Where to draw it. Default: <run file>.svg')
    parser.add_argument('--tolerance', type=float, default=TOLERANCE,
                        help=f'Inches a position may be from the path. Default {TOLERANCE}')


def command(args: argparse.Namespace, say: Callable[[str], None]) -> int:
    """Do ``compare``. Returns 0 when the run was as programmed."""
    run = load_run(Path(args.run_file))
    result = compare(run, Path(args.program).read_text(), args.tolerance)
    for note in result.notes:
        say(f'  {note}')
    for fault in result.faults:
        say(f'FAULT: {fault}')
    drawing = Path(args.svg) if args.svg else Path(args.run_file).with_suffix('.svg')
    drawing.write_text(draw(result))
    say(f'Drawing: {drawing}')
    say(f'{run.program}: ' + ('the run was as programmed' if result.passed
                              else f'{len(result.faults)} faults'))
    return 0 if result.passed else 1
