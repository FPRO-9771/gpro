"""The command line, driving the fake machine through the contract."""
import json

import pytest

from machine.cli import main
from machine.fake import FakeMachine, RealClock
from machine.rig import Situation

GCODE = 'G20 G90\nM3 S10000\nG1 X1 F120\nG1 Y1\nM5\nM30\n'


class Terminal:
    """Stands in for the screen and the keyboard."""

    def __init__(self, typed=()):
        self.lines = []
        self.typed = list(typed)

    def say(self, text):
        self.lines.append(str(text))

    def ask(self, prompt):
        self.lines.append(prompt)
        if not self.typed:
            raise EOFError
        return self.typed.pop(0)

    @property
    def text(self):
        return '\n'.join(self.lines)


def command(*argv, typed=(), situation=Situation(), speed=200):
    """Run one command line against a fast fake machine."""
    terminal = Terminal(typed)
    made = []

    def fake(args):
        made.append(FakeMachine(situation, clock=RealClock(speed=speed)).start())
        return made[0]

    code = main(['--fake', *argv], {'fake': fake}, say=terminal.say, ask=terminal.ask)
    return code, terminal, made[0]


def test_status_describes_the_machine():
    code, terminal, _ = command('status')
    assert code == 0
    assert terminal.lines[0].startswith('Ready')
    assert 'position trusted: no' in terminal.text
    assert 'not now:' in terminal.text and 'resume (Nothing is paused)' in terminal.text
    assert 'fake' in terminal.text


def test_jog_follows_the_move_to_its_end():
    code, terminal, machine = command('jog', 'x', '0.5')
    assert code == 0
    assert terminal.lines[-1].startswith('Ready')
    assert machine.status().position['x'] == pytest.approx(5.5)


def test_a_refused_action_says_why_and_fails():
    code, terminal, _ = command('resume')
    assert code == 1
    assert terminal.lines == ['Refused: Nothing is paused']


def test_with_no_machine_chosen_it_says_what_to_do():
    terminal = Terminal()
    assert main(['status'], {'fake': None}, say=terminal.say) == 2
    assert '--fake' in terminal.text


def test_the_same_commands_drive_the_mapper_on_the_simulated_board():
    from machine.mapper.simulated import SimulatedMachine

    terminal = Terminal()
    machines = {'sim': lambda args: SimulatedMachine(speed=args.speed).start()}
    assert main(['--sim', '--speed', '20', 'jog', 'x', '0.2'], machines,
                say=terminal.say) == 0, terminal.text
    assert 'jogging' in terminal.text and 'Ready' in terminal.lines[-1]


def test_run_writes_a_run_file(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    out = tmp_path / 'job.run.jsonl'
    code, terminal, _ = command('run', str(job), '--out', str(out), speed=20,
                                situation=Situation(work_zero_set=True))
    assert code == 0, terminal.text
    assert 'finished' in terminal.text
    records = [json.loads(line) for line in out.read_text().splitlines()]
    header, samples = records[0]['run'], records[1:]
    assert header['program'] == 'job.nc' and header['lines'] == 6
    assert 'capabilities' in header['before']
    assert len(samples) > 5
    assert [s['t'] for s in samples] == sorted(s['t'] for s in samples)
    assert samples[-1]['status']['program']['outcome'] == 'finished'
    assert samples[-1]['status']['position']['y'] == pytest.approx(1.0)
    assert any(s['status']['program']['line_reached'] == 3 for s in samples)
    assert 'capabilities' not in samples[0]['status']


def test_run_is_refused_without_work_zero(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    code, terminal, _ = command('run', str(job), '--out', str(tmp_path / 'out.jsonl'))
    assert code == 1
    assert 'Set work zero first' in terminal.text


def test_an_air_run_asks_first_and_does_nothing_on_a_no(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    code, terminal, machine = command('run', str(job), '--air', typed=['y', 'n'],
                                      situation=Situation(work_zero_set=True))
    assert code == 1
    assert 'no tool' in terminal.text and 'above the table' in terminal.text
    assert machine.status().program is None


def test_an_air_run_goes_ahead_on_three_yeses(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    code, terminal, machine = command(
        'run', str(job), '--air', '--out', str(tmp_path / 'air.jsonl'),
        typed=['y', 'y', 'y'], situation=Situation(work_zero_set=True))
    assert code == 0, terminal.text
    assert 'The spindle will start' in terminal.text
    assert json.loads((tmp_path / 'air.jsonl').read_text().splitlines()[0])['run']['air']


def test_check_reads_a_program_without_moving(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    code, terminal, machine = command('check', str(job))
    assert code == 0
    assert 'check of job.nc' in terminal.text and 'finished' in terminal.text
    assert machine.status().position['x'] == 5.0


def test_settings_and_raw_go_through_the_board_passage():
    code, terminal, _ = command('settings', '--save')
    assert code == 0 and 'steps_x' in terminal.text
    code, terminal, _ = command('raw', 'hello')
    assert terminal.lines == ['fake: hello']


def test_the_shell_drives_one_machine_through_a_whole_session(tmp_path):
    job = tmp_path / 'job.nc'
    job.write_text(GCODE)
    out = tmp_path / 'job.run.jsonl'
    code, terminal, machine = command('shell', typed=[
        'zero x y z',
        f'run {job} --out {out}',
        'press e-stop',
        'unlock',
        'release e-stop',
        'unlock',
        'spindle 12000',
        'spindle off',
        'fail home',
        'home',
        'nonsense',
        'quit',
    ])
    assert code == 0
    text = terminal.text
    assert 'program job.nc: line 6 of 6, finished' in text
    assert 'Alarm: The E-stop is pressed' in text
    assert 'Refused: Release the E-stop first' in text
    assert 'Homing did not find the switch' in text
    assert machine.status().state.value == 'alarm'


def test_the_shell_can_drop_and_restore_the_link():
    code, terminal, machine = command('shell', typed=['drop', 'jog x 1', 'restore', 'jog x 1'])
    assert 'Disconnected' in terminal.text
    assert 'Refused: Not connected to the machine' in terminal.text
    assert machine.status().position['x'] == pytest.approx(6.0)
