"""Comparing a recorded run with its program (machine/compare.py)."""
import dataclasses
import json

import pytest

from machine.cli import main
from machine.compare import Run, Sample, compare, draw, load_run
from machine.fake import FakeMachine, RealClock
from machine.mapper.simulated import SimulatedMachine
from machine.rig import Situation
from src.utils.gcode_reader import DWELL, RAPID, read_program

# A circle traced down, a flat lap with no X or Y word, a wait, and a path
# that goes there and back along one line
PROGRAM = '\n'.join([
    'G20 G90',
    'G00 X0 Y0 Z0',
    'G00 Z0.5000',
    'M03 S18000',
    'G04 P1',
    'G00 X1.5000 Y1.0000 Z0.2000',
    'G00 Z0.0000',
    'G04 P0.500',
    'G91',
    'G02 X0 Y0 Z-0.0500 I-0.5000 J0.0000 F30.0',
    'G02 X0 Y0 Z-0.0500 I-0.5000 J0.0000 F40.0',
    'G90',
    'G02 Z-0.1000 I-0.5000 J0.0000 F40.0',
    'G00 Z0.5000',
    'G00 X2.5000 Y0.5000 Z0.2000',
    'G01 Z-0.0500 F8.0',
    'G01 X3.5000 F40.0',
    'G01 X2.5000',
    'G00 Z0.5000',
    'M05',
    'G00 X0 Y0',
    'M30',
])
TOP_SPEED = 200.0


def recorded(gcode=PROGRAM, every=0.1) -> Run:
    """The run a perfect machine would record: a status every so often along the path."""
    path = read_program(gcode, 'grblhal')
    samples, clock = [], 0.0

    def sample(move, share, outcome='running'):
        samples.append(Sample(
            t=clock + move.seconds(TOP_SPEED) * share, position=move.point_at(share),
            feed=TOP_SPEED if move.kind == RAPID else (move.feed or 0.0), line=move.line,
            state='running', outcome=outcome, problem=None, spindle_on=move.spindle > 0,
            feed_override=100))

    for move in path.moves:
        duration = move.seconds(TOP_SPEED)
        steps = max(1, int(duration / every))
        for step in range(steps):
            sample(move, step / steps)
        clock += duration
    last = path.moves[-1]
    samples.append(Sample(t=clock, position=last.end, feed=0.0, line=path.line_count,
                          state='ready', outcome='finished', problem=None, spindle_on=False,
                          feed_override=100))
    return Run(program='job.nc', dialect='grblhal', speed=1.0, start=(0.0, 0.0, 0.0),
               top_speed=TOP_SPEED, samples=samples)


def changed(run: Run, when, **changes) -> Run:
    """The run with every sample that `when` picks changed."""
    samples = [dataclasses.replace(sample, **changes) if when(sample) else sample
               for sample in run.samples]
    return dataclasses.replace(run, samples=samples)


def faults(run: Run) -> str:
    return '\n'.join(compare(run, PROGRAM).faults)


def test_a_run_that_followed_the_program_passes():
    result = compare(recorded(), PROGRAM)

    assert result.faults == []
    assert result.passed
    assert all(place is not None for place in result.along)
    assert result.along == sorted(result.along)
    assert 'Deepest Z -0.1000, as programmed' in '\n'.join(result.notes)
    assert 'Programmed feed 40: up to 40 reported' in result.notes


def test_a_position_off_the_path_is_a_fault():
    run = recorded()
    middle = next(sample for sample in run.samples if sample.line == 17)
    moved = (middle.position[0], middle.position[1] + 0.01, middle.position[2])

    said = faults(changed(run, lambda sample: sample is middle, position=moved))

    assert 'inches from the nearest part of the path' in said
    assert f'line {middle.line}' in said


def test_a_pass_at_the_wrong_depth_is_off_the_path():
    """Depth is part of the path: the second lap of the circle, cut 0.01 too high."""
    run = recorded()
    lifted = dataclasses.replace(run, samples=[
        dataclasses.replace(s, position=(s.position[0], s.position[1], s.position[2] + 0.01))
        if s.line == 11 else s for s in run.samples])
    assert 'inches from the nearest part of the path' in faults(lifted)


def test_going_deeper_than_the_program_is_a_fault():
    run = recorded()
    deepest = min(run.samples, key=lambda sample: sample.position[2])
    below = (deepest.position[0], deepest.position[1], deepest.position[2] - 0.02)

    assert 'the program goes no deeper than -0.1000' in faults(
        changed(run, lambda sample: sample is deepest, position=below))


def test_a_lap_that_was_passed_over_is_a_fault():
    """Every position recorded is on the path, but a lap of the circle is missing."""
    run = recorded()
    lap = [s for s in run.samples if s.line == 11]
    took = lap[-1].t - lap[0].t
    without = [s if s.line < 11 else dataclasses.replace(s, t=s.t - took)
               for s in run.samples if s.line != 11]

    said = faults(dataclasses.replace(run, samples=without))

    assert 'some of the path was passed over' in said
    assert 'Lines 10 to 11 take at least 4.8 s' in said


def test_a_wait_cut_short_is_a_fault():
    run = recorded()
    hold = next(move for move in read_program(PROGRAM, 'grblhal').moves
                if move.kind == DWELL and move.dwell == 0.5)
    hurried = [dataclasses.replace(s, t=s.t - 0.5) if s.line > hold.line else s
               for s in run.samples if s.line != hold.line]

    said = faults(dataclasses.replace(run, samples=hurried))

    assert '0.5 s of it waiting' in said


def test_a_run_slowed_by_the_feed_override_is_not_faulted_for_its_time():
    run = recorded()
    slow = dataclasses.replace(run, samples=[
        dataclasses.replace(s, t=s.t * 2, feed=s.feed / 2, feed_override=50)
        for s in run.samples])
    assert faults(slow) == ''


def test_a_feed_above_the_programmed_feed_is_a_fault():
    said = faults(changed(recorded(), lambda sample: sample.line == 10, feed=60.0))
    assert 'the feed reported was 60; the program says 30' in said


def test_the_feed_is_not_judged_where_the_tool_comes_straight_back():
    """A drilled hole: down at the feed, back up the same line as a rapid. A status
    on the way up is on the way down too, as far as its position can say."""
    drilled = '\n'.join(['G20 G90 M03 S10000', 'G00 X1 Y1 Z0', 'G01 Z-0.25 F3.0', 'G00 Z0.5', 'M30'])
    run = recorded(drilled, every=0.03)
    assert any(s.line == 4 and s.feed == TOP_SPEED and -0.25 < s.position[2] < 0
               for s in run.samples)
    assert compare(run, drilled).faults == []


def test_the_line_the_machine_reports_may_run_ahead_of_the_tool():
    """As grblHAL's firmware did: position alone places a status."""
    run = recorded()
    ahead = dataclasses.replace(run, samples=[
        dataclasses.replace(s, line=s.line + 1) for s in run.samples])
    assert compare(ahead, PROGRAM).faults == []


def test_a_problem_or_a_program_that_did_not_finish_is_a_fault():
    run = recorded()
    cut_short = dataclasses.replace(run, samples=run.samples[:len(run.samples) // 2])
    said = faults(changed(cut_short, lambda sample: sample is cut_short.samples[-1],
                          outcome='failed', problem='A limit switch was hit'))

    assert 'the machine reported: A limit switch was hit' in said
    assert 'The program did not finish: it failed' in said
    assert 'the program ends at X0.0000 Y0.0000 Z0.5000' in said


def test_a_spindle_left_on_is_a_fault():
    run = recorded()
    assert 'The spindle was still on' in faults(
        changed(run, lambda sample: sample is run.samples[-1], spindle_on=True))


def test_a_program_the_reader_faults_is_reported():
    result = compare(recorded(), PROGRAM.replace('M05', 'M08'))
    assert 'The program itself: Line 20 (M08)' in result.faults[0]


def test_the_drawing_shows_both_and_marks_what_is_off_the_path():
    run = recorded()
    middle = next(sample for sample in run.samples if sample.line == 17)
    off = changed(run, lambda sample: sample is middle,
                  position=(middle.position[0], middle.position[1] + 0.05, middle.position[2]))

    good, bad = draw(compare(run, PROGRAM)), draw(compare(off, PROGRAM))

    assert good.startswith('<svg') and 'as programmed' in good
    assert '#d62728' not in good and '#d62728' in bad
    assert 'stroke-dasharray' in good  # The rapids


# --- With a machine: the run file the command line writes ---

SPEED = 20


def run_and_compare(tmp_path, machine_name, factory):
    job = tmp_path / 'job.nc'
    job.write_text(PROGRAM + '\n')
    out = tmp_path / 'job.run.jsonl'
    said = []
    typed = iter(['zero x y z', f'run {job} --out {out}', 'quit'])

    def ask(prompt):
        return next(typed)

    code = main([f'--{machine_name}', '--speed', str(SPEED), 'shell'], {machine_name: factory},
                say=said.append, ask=ask)
    assert code == 0, said
    assert json.loads(out.read_text().splitlines()[0])['run']['speed'] == SPEED

    lines = []
    code = main(['compare', str(out), str(job)], {}, say=lines.append)
    return code, '\n'.join(lines), load_run(out)


def test_a_run_on_the_fake_machine_compares_clean(tmp_path):
    code, said, run = run_and_compare(
        tmp_path, 'fake', lambda args: FakeMachine(clock=RealClock(speed=args.speed)).start())

    assert code == 0, said
    assert 'the run was as programmed' in said
    assert (tmp_path / 'job.run.svg').read_text().startswith('<svg')
    # The flat lap with no X or Y word was cut: a quarter of the way round it
    assert any(s.line == 13 and s.position[1] < 0.6 for s in run.samples)


def test_a_run_on_the_simulated_board_compares_clean(tmp_path):
    code, said, run = run_and_compare(
        tmp_path, 'sim', lambda args: SimulatedMachine(speed=args.speed).start())

    assert code == 0, said
    assert any(s.line == 13 and s.position[1] < 0.6 for s in run.samples)


def test_compare_fails_a_run_of_another_program(tmp_path):
    code, _, _ = run_and_compare(
        tmp_path, 'fake', lambda args: FakeMachine(clock=RealClock(speed=args.speed)).start())
    other = tmp_path / 'other.nc'
    other.write_text(PROGRAM.replace('I-0.5000', 'I-0.4000') + '\n')

    lines = []
    assert main(['compare', str(tmp_path / 'job.run.jsonl'), str(other)], {},
                say=lines.append) == 1
    assert any(line.startswith('FAULT') for line in lines)
