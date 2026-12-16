"""The parser, on lines the real firmware sent (see ``tests/machine/captures/``)."""
import pytest

from machine.grbl import protocol
from machine.grbl.protocol import (
    Alarm, Error, Feedback, Ok, Setting, StatusReport, Unknown, Welcome, parse_line,
)


def test_the_plain_replies():
    assert parse_line('ok') == Ok()
    assert parse_line('error:22') == Error(22)
    assert parse_line('ALARM:3') == Alarm(3)
    assert parse_line("GrblHAL 1.1f ['$' or '$HELP' for help]") == Welcome(
        "GrblHAL 1.1f ['$' or '$HELP' for help]")
    assert parse_line('') is None and parse_line('  \r') is None


def test_a_status_report_as_the_firmware_sends_it():
    report = parse_line('<Run|MPos:1.260,0.000,-2.500,10.000|Bf:52,1023|Ln:510|FS:300,8000'
                        '|Pn:XZE|WCO:0.000,1.000,0.000,0.000|Ov:100,90,110|H:1>')
    assert report.state == 'Run' and report.substate is None
    assert report.machine_position == (1.26, 0.0, -2.5, 10.0)
    assert report.work_offset == (0.0, 1.0, 0.0, 0.0)
    assert (report.feed, report.spindle_speed) == (300, 8000)
    assert report.buffer == (52, 1023)
    assert report.line == 510
    assert report.pins == 'XZE'
    assert report.overrides == (100, 90, 110)
    assert report.homed is True
    assert report.extra == {}


def test_a_hold_carries_its_substate():
    assert parse_line('<Hold:1|MPos:0,0,0|FS:0,0>').substate == 1
    assert parse_line('<Hold:0|MPos:0,0,0|FS:0,0>').substate == 0


def test_a_status_field_it_does_not_know_is_kept_as_text():
    report = parse_line('<Idle|MPos:0.000,0.000,0.000,0.000|Bf:100,1023|FS:0,0|A:S|Sc:|TLR:0>')
    assert isinstance(report, StatusReport)
    assert report.extra == {'A': 'S', 'Sc': '', 'TLR': '0'}
    assert 'A kept as text' in protocol.describe(report)


def test_a_field_with_a_value_that_is_not_a_number_is_kept_too():
    assert parse_line('<Idle|MPos:a,b|FS:0,0>').extra == {'MPos': 'a,b'}


@pytest.mark.parametrize('line, tag, value', [
    ('[MSG:Caution: Unlocked]', 'MSG', 'Caution: Unlocked'),
    ("[MSG:'$H'|'$X' to unlock]", 'MSG', "'$H'|'$X' to unlock"),
    ('[MSG:]', 'MSG', ''),
    ('[G59.1:0.000,0.000,0.000,0.000]', 'G59.1', '0.000,0.000,0.000,0.000'),
    ('[GC:G0 G54 G17 G21 G90 G94 G40 G49 G98 G50 M5 M9 T0 F0 S0.]', 'GC',
     'G0 G54 G17 G21 G90 G94 G40 G49 G98 G50 M5 M9 T0 F0 S0.'),
    ('[NVS STORAGE:*EEPROM]', 'NVS STORAGE', '*EEPROM'),
])
def test_bracketed_lines_are_feedback(line, tag, value):
    assert parse_line(line) == Feedback(tag, value)


def test_settings_and_what_they_are():
    assert parse_line('$100=250.00000') == Setting(100, '250.00000')
    line = parse_line('[SETTING:130|45|X-axis maximum travel|mm|6|#####0.000|||0|0]')
    info = protocol.parse_setting_info(line.value)
    assert (info.id, info.name, info.unit) == (130, 'X-axis maximum travel', 'mm')


def test_alarm_and_error_texts():
    line = parse_line('[ALARMCODE:10||EStop asserted. Clear and reset]')
    assert protocol.parse_code_text(line.value) == (10, 'EStop asserted. Clear and reset')
    assert protocol.parse_axes(parse_line('[AXS:4:XYZA]').value) == ['X', 'Y', 'Z', 'A']


@pytest.mark.parametrize('line', ['what is this', 'error:abc', 'ALARM:', '$N0=G54', '<>'])
def test_a_line_it_has_no_rule_for_is_unknown_and_never_an_exception(line):
    assert parse_line(line) == Unknown(line)
    assert 'NOT UNDERSTOOD' in protocol.describe(parse_line(line))


def test_command_builders():
    assert protocol.jog('x', 2.5, 300) == '$J=G91 G21 X2.5 F300'
    assert protocol.jog('a', -90, 3600.0) == '$J=G91 G21 A-90 F3600'
    assert protocol.set_work_zero(['x', 'z']) == 'G10 L20 P0 X0 Z0'
    assert protocol.set_work_zero_at({'x': -254, 'z': -1.5}) == 'G21 G10 L2 P0 X-254 Z-1.5'
    assert protocol.machine_move({'x': 1, 'y': 2}) == 'G21 G90 G53 G0 X1 Y2'
    assert protocol.probe_down(-12.5, 76.2) == 'G21 G90 G38.3 Z-12.5 F76.2'
    assert protocol.spindle_on(12000) == 'M3 S12000'
    assert protocol.format_number(-0.00001) == '0'
    assert protocol.format_number(1.23456) == '1.2346'


def test_a_probe_result_says_where_and_whether_it_touched():
    touched = protocol.probe_result(protocol.parse_line('[PRB:0.000,1.000,-8.250,0.000:1]'))
    assert touched == ((0.0, 1.0, -8.25, 0.0), True)
    nothing = protocol.probe_result(protocol.parse_line('[PRB:0.000,0.000,-8.000,0.000:0]'))
    assert nothing[1] is False
    assert protocol.probe_result(protocol.parse_line('ok')) is None
