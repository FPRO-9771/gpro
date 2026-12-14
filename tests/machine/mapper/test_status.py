"""Translating up: every row of the table in ``plans/machine-control/03-mapper.md``.

Records in, status out, with no board: ``StatusFolder`` is pure.
"""
from dataclasses import replace

import pytest

from machine.contract import (
    Action, Activity, AxisKind, InputKind, MachineKind, ProblemKind, ProgramOutcome, State,
)
from machine.grbl.protocol import Alarm, Welcome, parse_line
from machine.mapper.profile import OMIO_PICOBOB
from machine.mapper.status import Facts, StatusFolder
from tests.machine.helpers import SQUARE


def folder(*lines: str, **facts) -> StatusFolder:
    fold = StatusFolder(OMIO_PICOBOB, kind=MachineKind.SIMULATED)
    fold.facts = Facts(homing_enabled=True, **facts)
    hear(fold, *(lines or ['<Idle|MPos:0.000,0.000,0.000,0.000|FS:0,0>']))
    return fold


def hear(fold: StatusFolder, *lines: str) -> None:
    for line in lines:
        fold.hear(parse_line(line))


def report(state: str, rest: str = 'MPos:0.000,0.000,0.000,0.000|FS:0,0') -> str:
    return f'<{state}|{rest}>'


# --- The link ---

def test_before_anything_is_heard_it_is_disconnected():
    fold = StatusFolder(OMIO_PICOBOB)
    status = fold.status()
    assert status.state == State.DISCONNECTED
    assert [axis.name for axis in status.axes] == ['x', 'y', 'z', 'a']
    assert not status.actions[Action.STOP.value].allowed


def test_a_board_that_was_never_found_says_so_plainly():
    fold = StatusFolder(OMIO_PICOBOB)
    fold.not_found('Could not open /dev/nothing')
    problem = fold.status().problem
    assert problem.kind == ProblemKind.LINK_LOST
    assert 'not found' in problem.sentence
    assert problem.raw == 'Could not open /dev/nothing'


def test_a_dropped_link_fails_the_program_and_loses_the_position():
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    fold.zero_set(['x', 'y', 'z'])
    fold.program_started(SQUARE, is_check=False)
    fold.lost('unplugged')
    status = fold.status()
    assert status.state == State.DISCONNECTED
    assert status.problem.kind == ProblemKind.LINK_LOST
    assert 'E-stop' in status.problem.sentence
    assert status.program.outcome == ProgramOutcome.FAILED
    assert not status.homed and not status.position_trusted
    assert not any(status.work_zero_set.values())
    fold.not_found('still unplugged')
    assert 'E-stop' in fold.status().problem.sentence, 'it was connected: the warning stays'


# --- States ---

@pytest.mark.parametrize('board, state, activity', [
    ('Idle', State.READY, Activity.NONE),
    ('Jog', State.MOVING, Activity.JOGGING),
    ('Home', State.MOVING, Activity.HOMING),
    ('Run', State.MOVING, Activity.MOVING),
    ('Hold:0', State.PAUSED, Activity.MOVING),
    ('Hold:1', State.MOVING, Activity.MOVING),
    ('Hold', State.PAUSED, Activity.MOVING),
    ('Alarm', State.ALARM, Activity.NONE),
])
def test_each_board_state_with_no_program(board, state, activity):
    status = folder(report(board)).status()
    assert (status.state, status.activity) == (state, activity)


@pytest.mark.parametrize('board', ['Door:1', 'Sleep', 'Tool', 'Check', 'Banana'])
def test_a_state_with_no_translation_is_an_alarm_with_the_raw_text(board):
    status = folder(report(board)).status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.UNKNOWN
    assert status.problem.raw == board
    assert status.actions[Action.UNLOCK.value].allowed


@pytest.mark.parametrize('board, state', [
    ('Run', State.RUNNING), ('Idle', State.RUNNING), ('Hold:1', State.RUNNING),
    ('Hold:0', State.PAUSED),
])
def test_each_board_state_with_a_program_loaded(board, state):
    fold = folder()
    fold.program_started(SQUARE, is_check=False)
    hear(fold, report(board))
    status = fold.status()
    assert (status.state, status.activity) == (state, Activity.RUNNING)


def test_a_check_is_running_and_checking():
    fold = folder()
    fold.program_started(SQUARE, is_check=True)
    hear(fold, report('Check'))
    status = fold.status()
    assert (status.state, status.activity) == (State.RUNNING, Activity.CHECKING)
    fold.hold_asked = True
    assert fold.status().state == State.PAUSED, 'in a check, a pause is ours to keep'


def test_while_we_are_homing_silence_and_idle_are_both_homing():
    fold = folder()
    fold.homing_started()
    assert (fold.status().state, fold.status().activity) == (State.MOVING, Activity.HOMING)
    hear(fold, report('Idle'))   # between one axis and the next
    assert fold.status().activity == Activity.HOMING
    assert not fold.status().actions[Action.PAUSE.value].allowed


# --- Alarms and problems ---

@pytest.mark.parametrize('code, kind, trusted', [
    (1, ProblemKind.LIMIT, False),
    (2, ProblemKind.OFF_TABLE, True),
    (3, ProblemKind.UNKNOWN, False),
    (6, ProblemKind.HOMING_FAILED, False),
    (9, ProblemKind.HOMING_FAILED, False),
    (10, ProblemKind.ESTOP, False),
    (77, ProblemKind.UNKNOWN, False),
])
def test_each_alarm_number(code, kind, trusted):
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    fold.alarm_texts = {code: 'what the board calls it'}
    fold.zero_set(['x'])
    assert fold.status().position_trusted
    hear(fold, f'ALARM:{code}')
    status = fold.status()
    assert status.state == State.ALARM
    assert status.problem.kind == kind
    assert status.problem.raw == f'ALARM:{code} what the board calls it'
    assert status.position_trusted is trusted
    assert status.work_zero_set['x'] is trusted
    assert status.homed, 'homed is left as it was'


def test_an_alarm_found_on_connecting_takes_its_number_from_the_report():
    status = folder(report('Alarm:1')).status()
    assert status.problem.kind == ProblemKind.LIMIT


def test_an_alarm_that_gives_no_reason():
    status = folder(report('Alarm')).status()
    assert status.problem.kind == ProblemKind.UNKNOWN
    assert 'not said why' in status.problem.sentence


def test_the_estop_sentence_changes_once_it_is_released():
    fold = folder()
    hear(fold, 'ALARM:10', report('Alarm', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Pn:E'))
    status = fold.status()
    assert status.problem.sentence == 'The E-stop is pressed'
    assert not status.actions[Action.UNLOCK.value].allowed
    hear(fold, report('Alarm'))
    status = fold.status()
    assert status.problem.kind == ProblemKind.ESTOP
    assert 'was pressed' in status.problem.sentence
    assert status.actions[Action.UNLOCK.value].allowed


def test_the_alarm_is_forgotten_when_the_board_leaves_it():
    fold = folder()
    hear(fold, 'ALARM:1', report('Alarm'), report('Idle'))
    assert fold.status().problem is None
    hear(fold, report('Alarm'))
    assert fold.status().problem.kind == ProblemKind.UNKNOWN, 'a new alarm, not the old number'


def test_an_alarm_fails_the_program():
    fold = folder()
    fold.program_started(SQUARE, is_check=False)
    hear(fold, report('Run'), 'ALARM:1')
    status = fold.status()
    assert status.state == State.ALARM
    assert status.program.outcome == ProgramOutcome.FAILED


def test_a_problem_while_ready_lasts_until_the_next_accepted_action():
    fold = folder()
    fold.refuse(fold.refusal(15, '$J=G91 G21 X900 F100'))
    status = fold.status()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.OFF_TABLE
    assert "error:15 (to '$J=G91 G21 X900 F100')" in status.problem.raw
    fold.accepted()
    assert fold.status().problem is None
    assert fold.refusal(9, 'G0 X1').kind == ProblemKind.REFUSED


# --- A restart ---

@pytest.mark.parametrize('board', ['Run', 'Jog', 'Hold:0'])
def test_a_restart_while_moving_loses_the_position_with_no_alarm(board):
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    hear(fold, report(board))
    fold.hear(Welcome("GrblHAL 1.1f ['$' or '$HELP' for help]"))
    assert not fold.status().position_trusted


def test_a_restart_while_still_keeps_the_position():
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    fold.zero_set(['x'])
    fold.hear(Welcome('GrblHAL 1.1f'))
    assert fold.status().position_trusted and fold.status().work_zero_set['x']


def test_a_restart_fails_the_program_unless_it_was_expected():
    fold = folder()
    fold.program_started(SQUARE, is_check=True)
    fold.expect_restart()
    fold.hear(Welcome('GrblHAL 1.1f'))
    assert fold.status().program.outcome == ProgramOutcome.RUNNING
    fold.hear(Welcome('GrblHAL 1.1f'))
    assert fold.status().program.outcome == ProgramOutcome.FAILED


# --- Flags ---

def test_the_board_vouching_for_its_homing_is_believed_on_connecting():
    status = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1')).status()
    assert status.homed and status.position_trusted


def test_after_the_position_is_lost_the_boards_homed_flag_no_longer_restores_trust():
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    hear(fold, 'ALARM:10', report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|H:1'))
    status = fold.status()
    assert status.homed and not status.position_trusted


def test_without_word_from_the_board_every_flag_starts_false():
    status = folder(report('Idle', 'MPos:1.000,0.000,0.000,0.000|FS:0,0|WCO:1.000,0.000,0.000,0.000')).status()
    assert not status.homed and not status.position_trusted
    assert not any(status.work_zero_set.values()), 'a saved offset is not proof zero was set'


def test_homing_every_axis_one_at_a_time_makes_it_homed_and_trusted():
    fold = folder()
    fold.homing_started()
    fold.axis_homed('Z')
    fold.axis_homed('X')
    assert not fold.status().homed
    fold.axis_homed('Y')
    fold.homing_ended()
    status = fold.status()
    assert status.homed and status.position_trusted and status.state == State.READY


# --- Positions, units, inputs ---

def test_millimetres_become_inches_and_a_rotary_axis_stays_in_degrees():
    status = folder(report('Idle', 'MPos:25.400,50.800,-12.700,90.000|FS:762,12000'
                                   '|WCO:25.400,0.000,0.000,45.000')).status()
    assert status.machine_position == {'x': 1.0, 'y': 2.0, 'z': -0.5, 'a': 90.0}
    assert status.position == {'x': 0.0, 'y': 2.0, 'z': -0.5, 'a': 45.0}
    assert status.axis('a').kind == AxisKind.ROTARY
    assert status.spindle.on and status.spindle.rpm == 12000


def test_a_board_set_to_report_inches_is_not_converted():
    status = folder(report('Jog', 'MPos:1.0000,2.0000,0.0000,0.000|FS:30,0'),
                    report_inches=True).status()
    assert status.machine_position['x'] == 1.0
    assert status.feed == 30.0


def test_a_board_that_reports_work_position_is_understood():
    status = folder(report('Idle', 'WPos:0.000,0.000,0.000,0.000|FS:0,0'
                                   '|WCO:25.400,0.000,0.000,0.000')).status()
    assert status.position['x'] == 0.0 and status.machine_position['x'] == 1.0


def test_the_feed_is_the_speed_of_travel_in_inches_a_minute():
    assert folder(report('Jog', 'MPos:0.000,0.000,0.000,0.000|FS:762,0')).status().feed == 30.0
    assert folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:762,0')).status().feed == 0.0


def test_the_spindle_follows_the_accessory_field_when_there_is_one():
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,1000|A:S'))
    assert fold.status().spindle.on
    hear(fold, report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|A:'))
    assert not fold.status().spindle.on and fold.status().spindle.rpm == 0


def test_pin_letters_become_named_inputs():
    status = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Pn:XZ')).status()
    assert [(i.name, i.kind, i.active) for i in status.inputs] == [
        ('X/Z limit', InputKind.LIMIT, True), ('Y limit', InputKind.LIMIT, False),
        ('E-stop', InputKind.ESTOP, False)]
    assert not folder().status().input_named('X/Z limit').active, 'no Pn: nothing is pressed'


def test_a_pin_letter_the_profile_does_not_name_is_shown_by_its_letter():
    status = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Pn:YD')).status()
    assert status.input_named('D').kind == InputKind.OTHER
    assert status.input_named('D').active


def test_the_probe_is_listed_only_when_one_is_wired():
    assert folder().status().input_named('Probe') is None
    fold = StatusFolder(replace(OMIO_PICOBOB, has_probe=True))
    hear(fold, report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Pn:P'))
    assert fold.status().input_named('Probe').active
    assert fold.status().capabilities.has_probe


def test_a_board_with_other_axes_than_expected_is_shown_as_it_is():
    status = folder(report('Idle', 'MPos:0.000,0.000,0.000|FS:0,0')).status()
    assert [axis.name for axis in status.axes] == ['x', 'y', 'z']


def test_overrides_come_from_the_report():
    status = folder(report('Run', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Ov:50,100,120')).status()
    assert (status.overrides.feed, status.overrides.spindle) == (50, 120)


def test_a_field_the_parser_does_not_know_changes_nothing():
    status = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|FS:0,0|Zz:9|TLR:0')).status()
    assert status.state == State.READY


# --- Capabilities ---

def test_capabilities_come_from_the_profile_and_the_boards_own_facts():
    capabilities = folder(travel={'x': 31.5, 'a': None}, top_speed={'x': 196.85},
                          spindle_max=18000.0).status().capabilities
    assert capabilities.can_home and capabilities.homes_one_axis_at_a_time
    assert capabilities.travel == {'x': 31.5, 'y': None, 'z': None, 'a': None}
    assert capabilities.top_speed == {'x': 196.85}
    assert capabilities.spindle_range == [6000.0, 18000.0], "the board's maximum caps the top"
    assert capabilities.dialect == 'grblhal'


def test_a_board_whose_spindle_maximum_is_below_the_spindles_own_minimum():
    assert folder(spindle_max=1000.0).status().capabilities.spindle_range == [1000.0, 1000.0]


def test_homing_switched_off_on_the_board_means_it_cannot_home():
    fold = folder()
    fold.facts = Facts(homing_enabled=False)
    status = fold.status()
    assert not status.capabilities.can_home
    assert not status.actions[Action.HOME.value].allowed


# --- The line reached ---

def running(*lines: str) -> StatusFolder:
    fold = folder()
    fold.program_started(SQUARE, is_check=False)
    hear(fold, *lines)
    return fold


def test_the_line_reached_is_what_the_board_reports_not_what_it_has_taken_in():
    fold = running()
    fold.program_answered(11)
    hear(fold, report('Run', 'MPos:0.000,0.000,0.000,0.000|Ln:3|FS:0,0'))
    progress = fold.status().program
    assert progress.line_reached == 3 and not progress.line_approximate


def test_the_line_reached_never_goes_back():
    fold = running(report('Run', 'MPos:0.000,0.000,0.000,0.000|Ln:5|FS:0,0'),
                   report('Run', 'MPos:0.000,0.000,0.000,0.000|Ln:4|FS:0,0'))
    assert fold.status().program.line_reached == 5


def test_a_line_number_left_over_from_the_program_before_is_not_believed():
    fold = folder(report('Idle', 'MPos:0.000,0.000,0.000,0.000|Ln:9|FS:0,0'))
    fold.program_started(SQUARE, is_check=False)
    hear(fold, report('Run', 'MPos:0.000,0.000,0.000,0.000|Ln:9|FS:0,0'))
    assert fold.status().program.line_reached == 0
    hear(fold, report('Run', 'MPos:0.000,0.000,0.000,0.000|Ln:2|FS:0,0'))
    assert fold.status().program.line_reached == 2


def test_a_board_that_names_no_line_gives_the_line_taken_in_marked_approximate():
    fold = running()
    fold.program_answered(7)
    hear(fold, *[report('Run')] * 4)
    assert not fold.status().program.line_approximate
    hear(fold, report('Run'))
    progress = fold.status().program
    assert progress.line_approximate and progress.line_reached == 7


def test_in_a_check_the_line_reached_is_the_line_read():
    fold = folder()
    fold.program_started(SQUARE, is_check=True)
    fold.program_answered(6)
    assert fold.status().program.line_reached == 6


def test_how_a_program_ended_is_kept_and_cannot_be_changed_afterwards():
    fold = running()
    fold.program_ended(ProgramOutcome.FINISHED)
    assert fold.status().program.line_reached == 11
    fold.program_ended(ProgramOutcome.STOPPED)
    assert fold.status().program.outcome == ProgramOutcome.FINISHED
    assert fold.status().state == State.READY


def test_an_alarm_already_seen_is_not_overwritten_by_the_same_alarm_in_a_report():
    fold = folder()
    fold.hear(Alarm(1))
    hear(fold, report('Alarm:1'))
    assert fold.status().problem.kind == ProblemKind.LIMIT
