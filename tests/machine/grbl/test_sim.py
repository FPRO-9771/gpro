"""The simulated board. Where a test says "as the firmware did", the behaviour was
seen in ``tests/machine/captures/grblhal-simulator.json``; the rest is a guess
until bring-up."""
import pytest

from machine.grbl import protocol
from machine.grbl.protocol import StatusReport, parse_line
from machine.grbl.sim import PLANNER_BLOCKS, SimRig, SimTransport, SimulatedGrbl

HOMING = {22: '1', 20: '1'}


class Board:
    """A simulated board on a clock the test moves."""

    def __init__(self, **options):
        self.now = 0.0
        self.sim = SimulatedGrbl(clock=lambda: self.now, **options)

    def send(self, line: str):
        self.sim.feed(line.encode() + b'\n')
        return self.out()

    def byte(self, value: bytes):
        self.sim.feed(value)
        return self.out()

    def out(self):
        return [text for text in self.sim.take_output().decode().split('\r\n') if text]

    def after(self, seconds: float):
        self.now += seconds
        return self.out()

    def status(self) -> StatusReport:
        return parse_line(self.byte(b'?')[-1])


@pytest.fixture
def board():
    return Board()


def test_it_answers_ok_and_reports_idle(board):
    assert board.send('G21') == ['ok']
    status = board.status()
    assert status.state == 'Idle' and status.machine_position == (0, 0, 0, 0)
    assert status.buffer == (PLANNER_BLOCKS, 1023)


def test_a_reset_greets(board):
    assert board.byte(protocol.SOFT_RESET) == ["GrblHAL 1.1f ['$' or '$HELP' for help]"]


def test_every_report_parses(board):
    for command in ('$I', '$$', '$ES', '$EA', '$EE', '$#', '$G'):
        lines = board.send(command)
        assert lines[-1] == 'ok' and len(lines) > 1
        assert not any(isinstance(parse_line(text), protocol.Unknown) for text in lines)


# --- As the firmware did ---

def test_after_a_bad_line_every_line_is_refused_until_an_empty_one(board):
    assert board.send('this is not g-code') == ['error:2']
    assert board.send('G4 P0') == ['error:2']
    assert board.send('G1 X1 F100') == ['error:2']
    assert board.send('') == ['ok']
    assert board.send('G21') == ['ok']


def test_a_dollar_command_also_clears_the_error(board):
    board.send('G1 X1')
    assert board.send('G21') == ['error:22']
    assert board.send('$G')[-1] == 'ok'
    assert board.send('G21') == ['ok']


def test_a_move_runs_over_time_and_ok_means_only_taken_in(board):
    assert board.send('G91 G1 X10 F600') == ['ok']
    assert board.status().state == 'Run'
    board.after(0.5)
    status = board.status()
    assert status.state == 'Run' and status.machine_position[0] == pytest.approx(5.0)
    assert status.feed == 600
    board.after(0.6)
    assert board.status().state == 'Idle'
    assert board.status().machine_position[0] == 10


def test_check_mode_moves_nothing_and_leaving_it_resets(board):
    assert board.send('$C') == ['[MSG:Enabled]', 'ok']
    assert board.status().state == 'Check'
    assert board.send('G91 G1 X5 F100') == ['ok']
    board.after(5)
    assert board.status().machine_position[0] == 0
    assert board.send('G1 X5 Y') == ['error:2']
    left = board.send('$C')
    assert left[:2] == ['[MSG:Disabled]', 'ok'] and left[-1].startswith('GrblHAL')
    assert board.status().state == 'Idle'
    assert board.send('G21') == ['ok'], 'the error does not outlive the reset'


def test_a_dwell_is_in_seconds_answers_when_over_and_reports_idle(board):
    assert board.send('G4 P1') == []
    assert board.status().state == 'Idle'
    assert board.send('G21') == [], 'nothing else is read during a dwell'
    assert board.after(1.1) == ['ok', 'ok']


def test_the_line_number_is_reported_only_for_numbered_lines(board):
    board.send('N120 G91 G1 X1 F600')
    assert board.status().line == 120
    board.after(1)
    board.send('G1 X1')
    assert board.status().line is None


def test_an_arc_off_its_circle_is_error_33(board):
    assert board.send('G2 X10 Y0.5 I5 J0 F100') == ['error:33']
    board.send('')
    assert board.send('G2 X10 Y0 I5 J0 F600') == ['ok']
    board.after(0.785)           # half way round a half circle of radius 5
    x, y = board.status().machine_position[:2]
    assert (x, y) == pytest.approx((5.0, 5.0), abs=0.1), 'clockwise goes over the top'


def test_an_arc_with_no_axis_word_is_a_full_circle_as_the_firmware_did(board):
    """Seen on grblHAL's own simulator with unit 07's proving set."""
    board.send('G21 G90')
    board.send('G0 X10 Y0')
    board.after(60)
    assert board.send('G2 I-5 J0 F600') == ['ok']
    board.after(1.571)           # half way round a circle of radius 5
    x, y = board.status().machine_position[:2]
    assert (x, y) == pytest.approx((0.0, 0.0), abs=0.1), 'it is on the far side'
    board.after(60)
    assert board.status().machine_position[:2] == pytest.approx((10.0, 0.0))


def test_a_rotary_axis_is_not_scaled_in_inch_mode(board):
    board.send('G20 G91')
    board.send('G1 X1 A10 F100')
    board.after(600)
    position = board.status().machine_position
    assert position[0] == pytest.approx(25.4) and position[3] == 10


def test_feed_hold_slows_then_holds_and_resume_carries_on(board):
    board.send('G91 G1 X10 F600')
    board.after(0.5)
    board.byte(protocol.FEED_HOLD)
    held = board.status()
    assert (held.state, held.substate) == ('Hold', 1)
    board.after(1)
    assert board.status().substate == 0
    assert board.status().machine_position == held.machine_position
    assert board.byte(protocol.CYCLE_START) == ['[MSG:]']
    board.after(0.6)
    assert board.status().state == 'Idle'
    assert board.status().machine_position[0] == 10


def test_feed_hold_is_ignored_during_a_jog_and_holds_an_idle_board(board):
    board.send('$J=G91 G21 X10 F600')
    board.byte(protocol.FEED_HOLD)
    assert board.status().state == 'Jog'
    board.after(2)
    board.byte(protocol.FEED_HOLD)
    assert board.status().state == 'Hold'
    board.byte(protocol.CYCLE_START)
    assert board.status().state == 'Idle'


def test_jog_cancel_ends_a_jog_and_g_code_is_refused_during_one(board):
    assert board.send('$J=G91 G21 X10 F600') == ['ok']
    assert board.send('G21') == ['error:9']
    board.after(0.5)
    board.byte(protocol.JOG_CANCEL)
    status = board.status()
    assert status.state == 'Idle' and 0 < status.machine_position[0] < 10


def test_the_stop_byte_ends_a_move_where_it_is_with_no_alarm(board):
    board.send('M3 S6000')
    board.send('G91 G1 X10 F600')
    board.send('G1 X10')
    board.after(0.5)
    assert board.byte(protocol.STOP) == ['[MSG:Stop]']
    status = board.status()
    assert status.state == 'Idle' and status.spindle_speed == 0
    board.after(5)
    assert board.status().machine_position == status.machine_position, 'the queue is gone'


def test_a_reset_during_a_run_alarms_and_keeps_the_position(board):
    board.send('G91 G1 X10 F600')
    board.after(0.5)
    lines = board.byte(protocol.SOFT_RESET)
    assert lines[0] == 'ALARM:3' and lines[1].startswith('GrblHAL')
    assert lines[2] == "[MSG:'$H'|'$X' to unlock]"
    status = board.status()
    assert status.state == 'Alarm' and status.machine_position[0] == pytest.approx(5.0)
    assert board.send('G21') == ['error:9']
    assert board.send('$X') == ['[MSG:Caution: Unlocked]', 'ok']


def test_a_reset_during_a_jog_does_not_alarm(board):
    board.send('$J=G91 G21 X10 F600')
    board.after(0.5)
    assert board.byte(protocol.SOFT_RESET) == ["GrblHAL 1.1f ['$' or '$HELP' for help]"]
    assert board.status().state == 'Idle'


def test_it_takes_in_a_hundred_moves_then_holds_back_its_ok(board):
    board.send('G91 F600')
    answered = sum(board.send('G1 X1') == ['ok'] for _ in range(PLANNER_BLOCKS + 20))
    assert answered == PLANNER_BLOCKS
    assert board.status().buffer[0] == 0
    assert len(board.after(0.35)) == 3, 'an ok for each move that makes room'


def test_lines_still_queued_before_a_bad_one_are_carried_out(board):
    board.send('G91 F600')
    board.send('G1 X1')
    board.send('G1 X1')
    assert board.send('G1 X1 Y') == ['error:2']
    assert board.send('G1 X1') == ['error:2']
    board.after(5)
    assert board.status().machine_position[0] == 2


def test_the_spindle_speed_is_reported_and_held_to_the_maximum(board):
    board.send('M3 S6000')
    assert board.status().spindle_speed == 6000
    board.send('S99999')
    assert board.status().spindle_speed == 24000
    board.send('M5')
    assert board.status().spindle_speed == 0


def test_work_zero_shows_in_the_offset(board):
    board.send('$J=G91 G21 X5 F6000')
    board.after(1)
    board.send('G10 L20 P0 X0')
    offsets = [parse_line(text) for text in board.send('$#')]
    assert offsets[0].value.startswith('5.000')


def test_homing_is_refused_until_it_is_switched_on(board):
    assert board.send('$H') == ['error:5']
    assert board.send('$HX') == ['error:5']


# --- Guesses, until bring-up ---

def test_homing_is_silent_then_answers_ok_and_is_homed():
    board = Board(settings=HOMING)
    assert board.send('$H') == []
    assert board.byte(b'?') == [], 'no status while homing'
    board.byte(protocol.FEED_HOLD)
    assert board.after(7) == ['ok']
    assert board.sim.homed
    assert board.status().state == 'Idle'


def test_homing_one_axis_at_a_time_is_homed_when_all_are_done():
    board = Board(settings=HOMING)
    for axis in 'ZXY':
        assert not board.sim.homed
        board.send(f'$H{axis}')
        assert board.after(3) == ['ok']
    assert board.sim.homed
    assert board.send('$HA') == ['error:5'], 'A has no switch'


def test_a_reset_during_homing_is_alarm_6():
    board = Board(settings=HOMING)
    board.send('$H')
    board.after(1)
    assert board.byte(protocol.SOFT_RESET)[0] == 'ALARM:6'
    assert not board.sim.homed and board.status().state == 'Alarm'


def test_a_homing_rigged_to_fail_is_alarm_9():
    board = Board(settings=HOMING)
    board.sim.fail_next('home')
    board.send('$H')
    assert board.after(7) == ['ALARM:9']
    assert not board.sim.homed


def test_soft_limits_after_homing_refuse_a_jog_and_alarm_on_a_move():
    board = Board(settings=HOMING)
    board.send('$H')
    board.after(7)
    assert board.send('$J=G91 G21 X50 F600') == ['error:15']
    assert board.send('$J=G91 G21 X-50 F6000') == ['ok']
    board.after(1)
    assert board.send('G91 G0 X500') == ['ALARM:2']
    assert board.sim.homed, 'a soft limit keeps the position'


def test_the_estop_alarms_and_cannot_be_unlocked_while_it_is_in(board):
    board.send('M3 S6000')
    board.send('G91 G1 X10 F600')
    board.sim.press('E')
    assert board.out() == ['ALARM:10']
    status = board.status()
    assert status.state == 'Alarm' and status.pins == 'E' and status.spindle_speed == 0
    assert board.send('$X') == ['error:50']
    assert 'ALARM:10' in board.byte(protocol.SOFT_RESET)
    board.sim.release('E')
    assert board.send('$X')[-1] == 'ok'
    assert board.status().state == 'Idle'


def test_x_and_z_share_an_input_and_a_limit_alarms_only_with_hard_limits_on(board):
    board.sim.press('X')
    assert board.out() == []
    assert board.status().pins == 'XZ'
    board.sim.release('Z')
    assert board.status().pins is None
    board.send('$21=1')
    board.sim.press('Y')
    assert board.out() == ['ALARM:1']
    assert board.status().pins == 'Y'


def test_a_line_rigged_to_fail_by_its_number_or_its_place(board):
    board.sim.fail_line(30)
    assert board.send('N10 G21') == ['ok']
    assert board.send('N30 G21') == ['error:20']
    board.send('')
    board.sim.fail_line(2)
    assert board.send('G21') == ['ok']
    assert board.send('G21') == ['error:20']


def test_the_rig_presses_by_name_and_pulls_the_cable():
    sim = SimulatedGrbl()
    transport = SimTransport(sim)
    rig = SimRig(sim, transport)
    transport.open()
    rig.press('X/Z limit')
    assert sim.pressed == {'X', 'Z'}
    rig.release('x/z limit')
    rig.press('E-stop')
    assert b'ALARM:10' in transport.read(0.1)
    with pytest.raises(KeyError, match='no input called'):
        rig.press('door')
    rig.drop_link()
    with pytest.raises(protocol_error()):
        transport.read(0.01)
    rig.restore_link()
    transport.open()
    transport.write(b'?')
    assert b'<Alarm' in transport.read(0.1)


def protocol_error():
    from machine.grbl.errors import TransportError
    return TransportError


# --- Added for the mapper (unit 03). The spindle waiting and the feed override are
# --- as the firmware on a desk did them (the capture's ``spindle_waits_for_moves``
# --- and ``feed_override`` steps); the pulled cable is a guess until bring-up.

def test_a_spindle_command_waits_for_the_moves_before_it(board):
    board.send('G21 G91')
    assert board.send('M3 S8000') == ['ok'], 'nothing is moving: at once'
    board.send('G1 X10 F600')                       # one second
    assert board.send('M5') == [], 'its ok is held back'
    assert board.after(0.5) == [] and board.status().spindle_speed == 8000
    assert board.after(0.6) == ['ok']
    assert board.status().spindle_speed == 0


def test_the_spindle_state_is_reported_when_it_changes(board):
    board.status()
    board.send('M3 S8000')
    assert board.status().extra.get('A') == 'S'
    assert 'A' not in board.status().extra
    board.send('M5')
    assert board.status().extra.get('A') == ''


def test_a_feed_override_slows_the_cutting_moves_still_to_do(board):
    board.send('G21 G91')
    board.send('G1 X10 F600')                       # one second, as programmed
    board.send('G0 X10')
    board.after(0.5)
    board.status()
    for _ in range(5):
        board.byte(protocol.FEED_OVERRIDE['-10'])
    status = board.status()
    assert status.overrides == (50, 100, 100), 'said in the next report'
    assert status.feed == 300
    board.after(0.9)
    assert board.status().state == 'Run' and board.status().machine_position[0] < 10
    board.after(0.2)
    assert board.status().machine_position[0] >= 10, 'the half that was left took twice as long'
    board.byte(protocol.FEED_OVERRIDE['reset'])
    assert board.sim._feed_override == 100


def test_a_feed_override_leaves_rapids_alone(board):
    board.send('G21 G91')
    for _ in range(5):
        board.byte(protocol.FEED_OVERRIDE['-10'])
    board.send('G0 X50')                            # 2500 mm a minute: 1.2 seconds
    board.after(1.3)
    assert board.status().state == 'Idle'


def test_a_new_work_zero_is_in_the_next_report(board):
    for _ in range(3):
        board.status()
    board.send('G10 L20 P0 X5')
    assert board.status().work_offset is not None


def test_a_pulled_cable_switches_the_board_off():
    board = Board(settings=HOMING)
    board.send('$H')
    board.after(10)
    board.send('M3 S8000')
    board.send('G21 G91 G1 X-50 F300')
    board.after(1)
    board.sim.power_off()
    status = board.status()
    assert status.state == 'Idle' and status.spindle_speed == 0
    assert status.homed is False
    assert board.after(5) == [] and board.status().machine_position == status.machine_position


def test_a_rigged_jog_fails_with_an_error_that_is_not_the_edge_of_the_table(board):
    board.sim.fail_next('jog')
    assert board.send('$J=G91 G21 X5 F600') == ['error:16']
    assert board.send('$J=G91 G21 X5 F600') == ['ok']
