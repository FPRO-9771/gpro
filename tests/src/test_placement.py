"""Tests for turning a program for stock that lies along Y (src/utils/placement.py).

The programs are run, not read: every move of the turned program has to be the
move of the one along X, turned a quarter turn.
"""
import re

import pytest

from src.gcode_generator import GenerationSettings, ToolParams, WebGCodeGenerator
from src.pattern_expander import expand_all_operations
from src.utils.placement import turn_to_y
from tests import factories as f
from web.services.operation_service import OperationService

WIDTH = 2.0
CUTS = {
    'holes': [f.drill(f.single(3, 0.25), f.linear(1, 0.5, 'y+', 0.25, 4),
                      f.linear(9, 0.5, 'x-', 0.5, 5), f.grid(4, 0.5, 1, 0.5, 4, 3))],
    'circles': [f.circle(0.5, f.single(3, 0.5), f.linear(5, 1.2, 'x+', 1, 3)),
                f.circle(0.5, f.single(8, 1), compensation='exterior')],
    'hexagons': [f.hexagon(0.5, f.single(3, 0.5), f.single(6, 1.3))],
    'paths': [
        f.line(f.straight(1, 0.4), f.straight(3, 0.4, 0.2), f.arc_r(3, 1.4, 0.5, 'ccw'),
               f.straight(1, 1.4), f.straight(1, 0.4), compensation='interior'),
        f.line(f.straight(5, 0.5), f.straight(7, 1.5), f.straight(8, 0.5))],
    'cut-off': [f.line(f.straight(10, 0), f.straight(10, 2), compensation='exterior')],
}


def generate(operations, along_y, subroutines, lead_in):
    engine = OperationService.to_engine(
        f.stored(operations, 'drill' if operations[0]['type'] == 'drill' else 'cut'))
    settings = GenerationSettings(
        safety_height=0.5, travel_height=0.2, spindle_warmup_seconds=2,
        supports_subroutines=subroutines, supports_canned_cycles=False,
        gcode_base_path='C:\\X1 Y2\\GCode', max_x=30, max_y=30,
        circle_lead_in_type=lead_in, hexagon_lead_in_type=lead_in, line_lead_in_type=lead_in)
    params = ToolParams(spindle_speed=10000, feed_rate=20, plunge_rate=5, pecking_depth=0.05,
                        pass_depth=0.05, tool_diameter=0.125)
    drill = operations[0]['type'] == 'drill'
    return WebGCodeGenerator(
        settings, 'Rail', 0.125, along_y_width=WIDTH if along_y else None
    ).generate(expand_all_operations(engine), params if drill else None,
               None if drill else params, engine)


def run(result):
    """Every move the machine makes: code, where it ends, its arc's centre, and its feed."""
    at = {'X': 0.0, 'Y': 0.0, 'Z': 0.0}
    moves, relative = [], False

    def play(program):
        nonlocal relative
        for line in program.split('\n'):
            call = re.match(r'M98 \(-.*\\(\d+)\.nc\) L(\d+)', line)
            if call:
                for _ in range(int(call[2])):
                    play(result.subroutines[int(call[1])])
            elif line in ('G90', 'G91'):
                relative = line == 'G91'
            elif re.match(r'G0[0-3]\b', line):
                words = {word[0]: float(word[1:]) for word in line.split()[1:]}
                center = (at['X'] + words.get('I', 0), at['Y'] + words.get('J', 0))
                for axis in 'XYZ':
                    if axis in words:
                        at[axis] = words[axis] + (at[axis] if relative else 0)
                moves.append((line[:3], at['X'], at['Y'], at['Z'], *center, words.get('F', 0)))
    play(result.main_gcode)
    return moves


@pytest.mark.parametrize('lead_in', ['trace', 'ramp', 'none'])
@pytest.mark.parametrize('subroutines', [True, False])
@pytest.mark.parametrize('cuts', CUTS)
def test_along_y_is_along_x_turned_a_quarter_turn(cuts, subroutines, lead_in):
    along_x = generate(CUTS[cuts], False, subroutines, lead_in)
    along_y = generate(CUTS[cuts], True, subroutines, lead_in)
    assert bool(along_x.subroutines) == bool(along_y.subroutines)

    # Without the header and footer, which go to X0 Y0 either way
    before, after = run(along_x)[2:-2], run(along_y)[2:-2]

    assert len(before) == len(after) > 5
    for (code, x, y, z, cx, cy, feed), turned in zip(before, after):
        assert turned[0] == code    # An arc goes the same way round
        expected = [WIDTH - y, x, z, WIDTH - cy, cx, feed]
        if code in ('G00', 'G01'):  # No centre
            expected[3:5] = turned[4:6]
        assert list(turned[1:]) == pytest.approx(expected, abs=1e-6)


def test_the_header_and_footer_still_go_to_the_corner():
    program = generate(CUTS['holes'], True, True, 'trace').main_gcode.split('\n')

    assert program[:2] == ['G20 G90', 'G00 X0 Y0 Z0']
    assert program[-2:] == ['G00 X0 Y0', 'M30']


def test_only_moves_are_turned():
    lines = ['G04 P500', 'M98 (-C:\\X1 Y2\\1000.nc) L3', 'G00 Z0.5000', 'M99', '%']

    assert turn_to_y(lines, WIDTH) == lines


def test_a_word_by_itself_and_no_minus_zero():
    assert turn_to_y(['G00 Y2.0000', 'G91', 'G01 X0.5000 Y0.0000 F5.0', 'G90'], WIDTH) == [
        'G00 X0.0000', 'G91', 'G01 X0.0000 Y0.5000 F5.0', 'G90']
