"""Tests for src/utils/profile_ramp.py and the circle cuts built from it."""
import math
import re

import pytest

from src.gcode_generator import GenerationSettings, ToolParams, WebGCodeGenerator
from src.utils.profile_ramp import (
    calculate_circle_ramp_feed,
    calculate_circle_ramp_laps,
    generate_circle_lap,
    generate_circle_ramp_pass,
)

TOOL = 0.1875
DEPTH = 0.265
WORD = re.compile(r'([A-Z])(-?\d+\.?\d*)')


def settings(**changes):
    values = dict(
        safety_height=0.5, travel_height=0.2, spindle_warmup_seconds=2,
        supports_subroutines=True, supports_canned_cycles=True,
        gcode_base_path='C:\\Mach3\\GCode', max_x=25.0, max_y=32.0,
    )
    values.update(changes)
    return GenerationSettings(**values)


def params():
    return ToolParams(
        spindle_speed=10000, feed_rate=45.0, plunge_rate=8.0,
        pass_depth=0.0675, tool_diameter=TOOL,
    )


def circle(diameter, compensation='interior', x=2.0, y=2.0, **extra):
    return dict(center_x=x, center_y=y, diameter=diameter, compensation=compensation, **extra)


def generate(circles, **setting_changes):
    """The generator after cutting `circles`, and the main program's lines."""
    generator = WebGCodeGenerator(settings(**setting_changes), 'RampTest', DEPTH)
    return generator, generator.generate_circular_gcode(circles, params())


def cutting_moves(generator, lines):
    """
    Run a program and return each feed move as (start, end, centre), where a
    point is (x, y, z) and centre is None for a straight move.
    """
    moves = []
    position = [0.0, 0.0, 0.0]
    relative = False

    def run(program):
        nonlocal relative
        for line in program:
            words = {letter: float(number) for letter, number in WORD.findall(line.split('(')[0])}
            if line.startswith('M98'):
                number = int(re.search(r'(\d+)\.nc', line).group(1))
                repeats = int(re.search(r'L(\d+)', line).group(1))
                body = generator.subroutines[number].split('\n')
                for _ in range(repeats):
                    run(body)
            elif line == 'G91':
                relative = True
            elif line == 'G90':
                relative = False
            elif line[:3] in ('G00', 'G01', 'G02', 'G03'):
                start = tuple(position)
                for index, axis in enumerate('XYZ'):
                    if axis in words:
                        position[index] = words[axis] + (position[index] if relative else 0)
                if line[:3] != 'G00':
                    centre = None
                    if line[:3] in ('G02', 'G03'):
                        centre = (start[0] + words.get('I', 0), start[1] + words.get('J', 0))
                    moves.append((start, tuple(position), centre))

    run(lines)
    return moves


class TestCircleRampLaps:

    def test_big_circle_takes_one_lap_per_pass(self):
        assert calculate_circle_ramp_laps(0.9, 0.0675, 3.0) == 1

    def test_small_circle_takes_more_laps(self):
        # One lap of a 0.05" radius circle may drop 0.0165" at 3 degrees
        assert calculate_circle_ramp_laps(0.05, 0.0675, 3.0) == 5

    @pytest.mark.parametrize('radius', [0.01, 0.05, 0.25, 1.0, 3.0])
    def test_slope_is_never_steeper_than_the_ramp_angle(self, radius):
        laps = calculate_circle_ramp_laps(radius, 0.0675, 3.0)
        slope = math.degrees(math.atan((0.0675 / laps) / (2 * math.pi * radius)))
        assert slope <= 3.0 + 1e-6


class TestCircleRampFeed:

    def test_shallow_lap_is_cut_at_the_cutting_feed(self):
        assert calculate_circle_ramp_feed(0.9, 0.0675, 36.0, 8.0) == 36.0

    def test_descent_never_exceeds_the_plunge_rate(self):
        feed = calculate_circle_ramp_feed(0.05, 0.3, 36.0, 8.0)
        lap_length = math.hypot(2 * math.pi * 0.05, 0.3)
        assert feed < 36.0
        assert feed * 0.3 / lap_length == pytest.approx(8.0)


class TestCircleRampPass:

    def test_pass_is_relative_laps_that_add_up_to_the_pass_depth(self):
        lines = generate_circle_ramp_pass(0.05, 0.0675, 3.0, 36.0, 8.0)
        assert lines[0] == 'G91' and lines[-1] == 'G90'
        laps = lines[1:-1]
        assert len(laps) == 5
        assert all(lap.startswith('G02 X0 Y0 Z-0.0135 I-0.0500 ') for lap in laps)

    def test_approach_angle_sets_the_centre_offset(self):
        from_top = generate_circle_ramp_pass(0.5, 0.05, 3.0, 36.0, 8.0, approach_angle=0)
        assert 'J-0.5000' in from_top[1]

    def test_flat_lap(self):
        assert generate_circle_lap(0.5, 36.0) == 'G02 I-0.5000 J-0.0000 F36.0'


class TestCircleCutsRampAlongTheProfile:

    @pytest.mark.parametrize('subroutines', [True, False])
    @pytest.mark.parametrize('compensation', ['interior', 'exterior'])
    @pytest.mark.parametrize('diameter', [0.205, 0.5, 2.0, 3.25, 6.0])
    def test_every_cutting_move_stays_on_the_cut_circle(self, diameter, compensation, subroutines):
        offset = -TOOL / 2 if compensation == 'interior' else TOOL / 2
        cut_radius = diameter / 2 + offset
        generator, lines = generate(
            [circle(diameter, compensation)], supports_subroutines=subroutines)

        moves = cutting_moves(generator, lines)
        assert moves
        for start, end, centre in moves:
            assert centre == pytest.approx((2.0, 2.0), abs=1e-3)
            for x, y, _ in (start, end):
                assert math.hypot(x - 2.0, y - 2.0) == pytest.approx(cut_radius, abs=1e-3)
        assert generator.warnings == []

    def test_reaches_full_depth_and_finishes_with_a_flat_lap(self):
        generator, lines = generate([circle(2.0)])
        moves = cutting_moves(generator, lines)

        depths = [end[2] for _, end, _ in moves]
        assert depths == sorted(depths, reverse=True)
        assert depths[-1] == pytest.approx(-DEPTH, abs=1e-3)
        last_start, last_end, _ = moves[-1]
        assert last_start[2] == pytest.approx(last_end[2])
        assert len(moves) == 5  # four passes of one lap, then the flat lap

    def test_first_pass_is_slower_and_inline_and_the_rest_share_a_subroutine(self):
        generator, lines = generate([circle(2.0), circle(2.0, x=6.0)])
        assert len(generator.subroutines) == 1
        assert sum('M98' in line and line.endswith('L3') for line in lines) == 2
        assert 'F25.2' in next(line for line in lines if line.startswith('G02'))
        assert 'F36.0' in generator.subroutines[1100]

    def test_no_first_pass_reduction_runs_every_pass_from_the_subroutine(self):
        generator, lines = generate([circle(2.0)], first_pass_feed_factor=1.0)
        assert sum(line.endswith('L4') for line in lines) == 1

    def test_starts_on_the_profile_at_the_approach_angle(self):
        manual = circle(2.0, lead_in_mode='manual', lead_in_type='helical', lead_in_approach_angle=0)
        _, lines = generate([manual])
        assert lines[0] == 'G00 X2.0000 Y2.9062 Z0.2000'

    def test_hold_time_dwells_once_before_cutting(self):
        _, lines = generate([circle(2.0, hold_time=1.5)])
        assert lines[2] == 'G04 P1500'
        assert sum(line.startswith('G04') for line in lines) == 1

    def test_circle_no_bigger_than_the_tool_plunges_with_a_warning(self):
        generator, lines = generate([circle(TOOL)])
        assert any('plunging' in warning for warning in generator.warnings)
        assert not any('X0 Y0 Z' in line for line in lines)


class TestCirclesAreCutInTheOrderGiven:

    def test_a_circle_with_its_own_lead_in_does_not_jump_the_queue(self):
        plunged = circle(3.25, 'exterior', lead_in_mode='manual', lead_in_type='none')
        _, lines = generate([circle(2.0), plunged])
        starts = [line for line in lines if line.startswith('G00 X')]
        assert starts == ['G00 X2.9062 Y2.0000 Z0.2000', 'G00 X3.7188 Y2.0000 Z0.2000']

    def test_ramp_circles_share_a_subroutine_by_size(self):
        generator, lines = generate(
            [circle(1.0), circle(2.0), circle(1.0, x=6.0)], circle_lead_in_type='ramp')
        calls = [re.search(r'(\d+)\.nc', line).group(1) for line in lines if 'M98' in line]
        assert calls == ['1100', '1101', '1100']
        assert len(generator.subroutines) == 2
