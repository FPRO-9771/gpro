"""The board passage: identity, settings, the known-good set, the traffic."""
import json

from machine.grbl.protocol import parse_line
from machine.mapper import board
from machine.mapper.profile import OMIO_PICOBOB


def records(*lines):
    return [parse_line(line) for line in lines]


def test_identity_from_what_the_board_says_of_itself():
    identity, axes = board.identity_from(records(
        '[VER:1.1f.20261212:]', '[OPT:VNML+,100,1024,4,0]', '[AXS:4:XYZA]',
        '[FIRMWARE:grblHAL]', '[DRIVER:RP2040]', '[BOARD:PicoBOB]'))
    assert identity == 'grblHAL 1.1f.20261212 on PicoBOB (RP2040)'
    assert axes == 'XYZA'
    assert board.identity_from(records('[VER:1.1f.20261212:]')) == ('grblHAL 1.1f.20261212', None)


def test_facts_are_read_from_the_settings_in_inches():
    settings = board.settings_from(records(
        '$13=0', '$22=1', '$27=2.500', '$30=24000.000', '$31=0.000',
        '$110=5080.000', '$112=2540.000', '$113=3600.000',
        '$130=558.800', '$131=812.800', '$132=0.000', '$133=0.000'))
    facts = board.facts_from(settings, 'a board', 'XYZA', OMIO_PICOBOB)
    assert facts.travel == {'x': 22.0, 'y': 32.0, 'z': None, 'a': None}
    assert facts.top_speed == {'x': 200.0, 'z': 100.0, 'a': 3600.0}, 'a rotary axis stays in degrees'
    assert facts.homing_enabled and not facts.report_inches
    assert (facts.spindle_min, facts.spindle_max) == (None, 24000.0)
    assert facts.pull_off_mm == 2.5


def test_settings_carry_their_names_and_units():
    settings = board.settings_from(records('$100=250.000', '$999=1'))
    details = board.details_from(records(
        '[SETTING:100|X-axis|X-axis travel resolution|step/mm|6|###0.000||]'))
    described = board.describe(settings, details, board.KnownGood())
    assert (described[0].id, described[0].name, described[0].unit) == (
        '$100', 'X-axis travel resolution', 'step/mm')
    assert (described[1].name, described[1].unit) == ('Setting 999', None)
    assert not any(setting.differs for setting in described), 'nothing is saved to differ from'


def test_the_known_good_set_is_a_file_and_marks_what_has_changed(tmp_path):
    path = tmp_path / 'known_good_settings.json'
    board.KnownGood(path).save({100: '250.000', 22: '1'}, 'grblHAL on PicoBOB')
    saved = json.loads(path.read_text())
    assert saved['settings'] == {'22': '1', '100': '250.000'} and saved['board']
    known = board.KnownGood(path)
    described = board.describe({100: '300.000', 22: '1', 5: '0'}, {}, known)
    assert [(s.id, s.differs) for s in described] == [
        ('$5', True), ('$22', False), ('$100', True)]


def test_the_boards_own_words_for_its_numbers():
    texts = board.code_texts_from(records(
        '[ALARMCODE:1||Hard limit has been triggered.]', '[ERRORCODE:2||Bad number]'),
        'ALARMCODE')
    assert texts == {1: 'Hard limit has been triggered.'}


def test_the_traffic_leaves_out_status_requests_and_unchanged_reports():
    traffic = board.Traffic(lines=3)
    for direction, text in [('>', '?'), ('<', '<Idle|MPos:0>'), ('<', '<Idle|MPos:0>'),
                            ('>', 'G0 X1'), ('<', 'ok'), ('<', '<Run|MPos:0>')]:
        traffic.hear(direction, text)
    assert [line.split(' ', 1)[1] for line in traffic.lines()] == [
        '> G0 X1', '< ok', '< <Run|MPos:0>'], 'and only the most recent are kept'
