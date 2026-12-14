"""Capture, replay and the kit's command line, against the simulated board."""
import json
from pathlib import Path

import pytest

from machine.grbl import capture as capturing
from machine.grbl.__main__ import main
from machine.grbl.capture import (
    INPUTS, MOVES, STEP_NAMES, STEPS, Capture, CaptureFile, progress, replay, unknown_lines,
)
from machine.grbl.sim import SimRig, SimTransport, SimulatedGrbl

CAPTURES = sorted((Path(__file__).parents[1] / 'captures').glob('*.json'))
QUICK = ['build_info', 'wrong_line', 'modal_state']


class Terminal:
    def __init__(self, typed=()):
        self.lines, self.typed = [], list(typed)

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


def bench(tmp_path, typed=(), rig=True, pretend=True):
    sim = SimulatedGrbl(speed=50)
    transport = SimTransport(sim)
    terminal = Terminal(typed)
    file = CaptureFile(tmp_path / 'capture.json')
    capture = Capture(transport, file, say=terminal.say, ask=terminal.ask,
                      rig=SimRig(sim, transport) if rig else None, pretend=pretend,
                      show_traffic=False)
    return capture, file, terminal, sim


# --- Captures are test data ---

def test_there_is_a_capture_from_the_real_firmware():
    assert any('grblhal-simulator' in path.name for path in CAPTURES)


@pytest.mark.parametrize('path', CAPTURES, ids=lambda path: path.name)
def test_the_parser_knows_every_line_of_every_capture(path):
    """A surprise from the board is first a failure here, then a fix to the parser
    and to the simulator."""
    unknown = unknown_lines(CaptureFile(path))
    assert [f'{event.step}: {event.text}' for event in unknown] == []
    assert len(replay(CaptureFile(path))) > 100


# --- The steps ---

def test_step_names_are_unique_and_the_steps_that_move_come_last():
    assert len(set(STEP_NAMES)) == len(STEP_NAMES)
    groups = [step.group for step in STEPS]
    first_move = min(i for i, group in enumerate(groups) if group in MOVES)
    assert all(group in MOVES for group in groups[first_move:])
    assert INPUTS in groups[:first_move]


def test_every_action_of_every_step_can_be_carried_out():
    for step in STEPS:
        for action in step.script:
            assert hasattr(Capture, f'_do_{action[0]}'), (step.name, action)


def test_the_plan_s_steps_are_all_there():
    for name in ('welcome', 'settings', 'error_codes', 'check_mode', 'dwell', 'line_numbers',
                 'arc_off_circle', 'input_estop', 'hard_limit_alarm', 'jog_each_axis',
                 'jog_cancel', 'hold_during_jog', 'reset_during_move', 'rotary_inches',
                 'home_x', 'homing_hold_and_reset', 'homing_fails', 'soft_limit',
                 'onto_limit_switch', 'close_port_during_move', 'spindle',
                 'program_bad_line', 'program_many_short_moves'):
        assert name in STEP_NAMES


# --- Running one ---

def test_a_capture_records_what_was_sent_and_what_came_back(tmp_path):
    capture, file, _, _ = bench(tmp_path)
    assert capture.run(only=QUICK, yes=True) == 3
    events = file.events('wrong_line')
    assert [text for _, direction, text in events if direction == '>'] == [
        'this is not g-code', 'G4 P0', '', 'G4 P0']
    assert [text for _, direction, text in events if direction == '<'] == [
        'error:2', 'error:2', 'ok', 'ok']
    assert [at for at, _, _ in events] == sorted(at for at, _, _ in events)
    assert file.data['board'] == 'simulator'


def test_the_file_is_read_back_as_it_was_written_one_event_a_line(tmp_path):
    capture, file, _, _ = bench(tmp_path)
    capture.run(only=QUICK, yes=True)
    again = CaptureFile(file.path)
    assert again.data == file.data
    assert json.loads(file.path.read_text()) == file.data
    assert '    [0.0, ">", "$I"],' in file.path.read_text().splitlines()


def test_a_capture_carries_on_where_it_stopped(tmp_path):
    capture, file, _, _ = bench(tmp_path, typed=['', 's', 'q'])
    assert capture.run() == 1
    states = progress(file)
    assert (states['welcome'], states['build_info'], states['settings']) == (
        'done', 'skipped', 'to do')

    capture, file, terminal, _ = bench(tmp_path, typed=['', 'q'])
    capture.run()
    assert '== welcome' not in terminal.text, 'a step done is not offered again'
    assert progress(file)['build_info'] == 'done', 'a step skipped is'


def test_switches_are_pressed_by_the_rig_on_a_pretend_board(tmp_path):
    capture, file, _, _ = bench(tmp_path)
    capture.run(only=['input_x_limit'], yes=True)
    texts = [text for _, _, text in file.events('input_x_limit')]
    assert 'press X limit (by the rig)' in texts
    assert any('Pn:XZ' in text for text in texts), 'X and Z share an input'
    assert 'Pn:' not in texts[-1]


def test_without_a_rig_the_person_is_asked_to_press(tmp_path):
    capture, file, terminal, sim = bench(tmp_path, typed=['', '', ''], rig=False)
    capture.run(only=['input_y_limit'])
    assert 'Press and HOLD the Y limit, then press Enter' in terminal.text
    assert 'Release the Y limit' in terminal.text
    assert 'press Y limit (by hand)' in [t for _, _, t in file.events('input_y_limit')]


def test_with_yes_a_step_that_needs_a_person_is_skipped(tmp_path):
    capture, file, terminal, _ = bench(tmp_path, rig=False)
    assert capture.run(only=['input_y_limit', 'soft_limit'], yes=True) == 0
    assert progress(file)['input_y_limit'] == 'skipped'
    assert 'needs a person' in terminal.text


def test_nothing_that_moves_is_offered_until_the_estop_is_confirmed(tmp_path):
    capture, file, terminal, sim = bench(tmp_path, typed=['no'], pretend=False)
    assert capture.run(only=['jog_cancel']) == 0
    assert '00-hardware.md' in terminal.text and 'Stopping here' in terminal.text
    assert sim.lines == [] and file.data['estop_confirmed'] is None

    capture, file, terminal, sim = bench(tmp_path, typed=['confirmed', ''], pretend=False)
    assert capture.run(only=['jog_cancel']) == 1
    assert 'THIS MOVES THE MACHINE' in terminal.text
    assert file.data['estop_confirmed']['by'] == 'typed at the capture'
    assert '$J=G91 G21 X30 F300' in sim.lines


def test_a_step_by_hand_records_what_the_person_types(tmp_path):
    capture, file, terminal, _ = bench(
        tmp_path, typed=['', '/note switch taped over', '$X', '/status', '/done'])
    capture.run(only=['homing_fails'])
    events = [(direction, text) for _, direction, text in file.events('homing_fails')]
    assert ('#', 'switch taped over') in events
    assert ('>', '$X') in events and ('<', 'ok') in events
    assert any(text.startswith('<Idle') for _, text in events)


def test_closing_and_opening_the_port_is_noted_and_the_board_carries_on(tmp_path, monkeypatch):
    monkeypatch.setattr(capturing, 'STEPS', (capturing.Step(
        'close', capturing.MOTION, 'close and open',
        (capturing.line('$J=G91 G21 X25 F300'), capturing.reopen(0.05), capturing.idle(5))),))
    capture, file, _, sim = bench(tmp_path)
    capture.run(yes=True)
    texts = [text for _, _, text in file.data['steps']['close']['events']]
    assert 'closing the port' in texts and 'opening the port again' in texts
    assert sim.position['X'] == 25


# --- The kit's command line ---

def kit(*argv, typed=()):
    terminal = Terminal(typed)
    return main(list(argv), say=terminal.say, ask=terminal.ask), terminal


def test_capture_then_list_then_replay_from_the_command_line(tmp_path):
    path = str(tmp_path / 'kit.json')
    code, terminal = kit('capture', '--sim', '--file', path, '--yes', '--quiet',
                         '--only', *QUICK)
    assert code == 0 and '3 done' in terminal.text

    code, terminal = kit('capture', '--file', path, '--list')
    assert 'Nothing moves' in terminal.text and 'Motion' in terminal.text
    assert any(line.split()[:2] == ['done', 'build_info'] for line in terminal.lines)
    assert any(line.split()[:3] == ['to', 'do', 'welcome'] for line in terminal.lines)

    code, terminal = kit('replay', path)
    assert code == 0
    assert '== wrong_line ==' in terminal.text and 'error 2' in terminal.text
    assert '0 not understood' in terminal.lines[-1]


def test_replay_fails_on_a_line_the_parser_does_not_know(tmp_path):
    file = CaptureFile(tmp_path / 'odd.json')
    file.record('welcome', [[0.0, '<', 'ok'], [0.1, '<', 'something new from the board']])
    code, terminal = kit('replay', str(file.path), '--unknown')
    assert code == 1
    assert 'something new from the board' in terminal.text
    assert 'NOT UNDERSTOOD' in terminal.text and '1 not understood' in terminal.lines[-1]


def test_yes_is_only_for_a_pretend_board(tmp_path):
    code, terminal = kit('capture', '--port', '/dev/not-a-port', '--yes',
                         '--file', str(tmp_path / 'x.json'))
    assert code == 2 and 'pretend' in terminal.text


def test_a_port_that_cannot_be_opened_says_so_and_how_to_free_it(tmp_path):
    code, terminal = kit('console', '--port', '/dev/not-a-port')
    assert code == 1
    assert 'Could not open /dev/not-a-port' in terminal.text
    assert 'python -m machine.server stop' in terminal.text


def test_the_console_sends_what_is_typed_and_shows_how_each_reply_was_read(tmp_path):
    log = tmp_path / 'traffic.log'
    code, terminal = kit('console', '--sim', '--log', str(log),
                         typed=['$X', 'bogus', '/status', '/note hello', '/quit'])
    assert code == 0
    import time
    time.sleep(0.1)
    text = terminal.text
    assert 'error:2' in text and 'error 2' in text
    assert '<Idle|' in text and 'status Idle' in text
    written = log.read_text()
    assert '> bogus' in written and '< error:2' in written and '# hello' in written


def test_ports_lists_without_failing():
    code, _ = kit('ports')
    assert code == 0
