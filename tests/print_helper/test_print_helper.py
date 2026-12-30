"""The print helper, against a pretend printer and a pretend GPRO."""
import json
import re
import threading
import time

import pytest

from print_helper import bambu, updates, words
from print_helper.bambu import CouldNotSend, MayHaveStarted, Printer, merge
from print_helper.helper import Gpro, GproError, Helper
from print_helper.updates import Updates
from web.services.print_helper_service import PrintHelperService

SOON = time.time() + 3600
ID = '11111111-2222-3333-4444-555555555555'
# As the A1 sent it on 29 December 2026
AMS = {'ams': [{'id': '0', 'tray': [
    {'id': '0', 'tray_type': 'PLA', 'tray_sub_brands': 'PLA Basic', 'tray_color': '9D2235FF'},
    {'id': '1', 'tray_type': 'PLA', 'tray_sub_brands': 'PLA Basic', 'tray_color': '000000FF'},
    {'id': '2'},
    {'id': '3', 'tray_type': '', 'tray_color': '00000000'}]}]}


class Client:
    """The printer's end of the messages: ``answers`` are what it says when told to print."""

    def __init__(self, printer, *answers):
        self.printer, self.answers, self.asked = printer, answers, []
        self.really = None      # what it is doing, if that isn't what it said last

    def publish(self, topic, payload, qos):
        assert qos == 0
        said = json.loads(payload)
        if 'pushing' in said:       # asked how it is
            answers = [{'gcode_state': self.really or self.printer.state['gcode_state']}]
        else:
            self.asked.append(said)
            answers = self.answers
        for answer in answers:
            threading.Timer(.01, self.printer.hear, [json.dumps({'print': answer})]).start()
        return type('Sent', (), {'rc': 0})


@pytest.fixture
def files(monkeypatch):
    """The printer's memory card."""
    card = {'mine.3mf': b'', f'gpro-{ID[::-1]}.gcode.3mf': b'old'}

    class Files:
        def __init__(self, address, code): pass
        def nlst(self): return list(card)
        def delete(self, name): del card[name]
        def put(self, name, content): card[name] = content
        def size(self, name): return len(card[name])
        def close(self): pass
    monkeypatch.setattr(bambu, 'Files', Files)
    return card


def make(*answers, **state):
    printer = Printer({'id': 7, 'ip_address': '10.0.0.9', 'access_code': 'x'}, {}, lambda: None)
    printer.client, printer.serial = Client(printer, *answers), 'SERIAL'
    printer.hear(json.dumps({'print': {'gcode_state': 'IDLE', 'ams': AMS, **state}}))
    return printer


def started(id=ID):
    return {'gcode_state': 'RUNNING', 'gcode_file': f'gpro-{id}.gcode.3mf'}


# --- Printing ---

def test_a_print_is_sent_and_started_once(files):
    printer = make({'command': 'project_file', 'result': 'success'}, started())
    printer.print(ID, 'Bracket', 1, b'content', SOON)
    assert files == {'mine.3mf': b'', f'gpro-{ID}.gcode.3mf': b'content'}     # only our old one went
    asked, = printer.client.asked
    assert asked['print']['ams_mapping'] == [1] and asked['print']['use_ams'] is True
    assert asked['print']['url'].endswith(f'gpro-{ID}.gcode.3mf')
    status = printer.status()
    assert (status['state'], status['print_id']) == ('printing', ID)


def test_the_spool_outside_does_not_use_the_ams(files):
    printer = make(started())
    printer.print(ID, 'Bracket', words.OUTSIDE_SPOOL, b'content', SOON)
    assert printer.client.asked[0]['print']['use_ams'] is False


@pytest.mark.parametrize('state', ['RUNNING', 'PAUSE', 'PREPARE'])
def test_nothing_goes_to_a_busy_printer(files, state):
    printer = make(gcode_state=state)
    before = dict(files)
    with pytest.raises(CouldNotSend, match='busy'):
        printer.print(ID, 'Bracket', 1, b'content', SOON)
    assert files == before and not printer.client.asked


def test_half_a_file_is_not_started(files, monkeypatch):
    monkeypatch.setattr(bambu.Files, 'size', lambda self, name: 3)
    printer = make()
    with pytest.raises(CouldNotSend, match='Only part'):
        printer.print(ID, 'Bracket', 1, b'content', SOON)
    assert not printer.client.asked


def test_a_refused_print_has_not_started(files):
    printer = make({'command': 'project_file', 'result': 'fail', 'reason': 'no card'})
    with pytest.raises(CouldNotSend, match='no card'):
        printer.print(ID, 'Bracket', 1, b'content', SOON)


def test_silence_after_the_start_may_be_a_print(files, monkeypatch):
    monkeypatch.setattr(bambu, 'START_WITHIN', .05)
    # Still saying how the last one ended is not an answer
    printer = make({'gcode_state': 'FAILED'})
    with pytest.raises(MayHaveStarted):
        printer.print(ID, 'Bracket', 1, b'content', SOON)
    assert len(printer.client.asked) == 1


def test_two_printers_do_not_wait_for_each_other(files):
    """One jams while the other prints."""
    first, second = make(started()), make(started(ID[::-1]))
    first.print(ID, 'Bracket', 0, b'one', SOON)
    second.print(ID[::-1], 'Gear', 1, b'two', SOON)
    first.hear(json.dumps({'print': {'gcode_state': 'PAUSE', 'print_error': 0x12008014}}))
    assert (first.status()['state'], second.status()['state']) == ('paused', 'printing')
    assert second.status()['print_id'] == ID[::-1] and 'problem' not in second.status()


def test_a_print_is_not_started_late(files, monkeypatch):
    """The Mac was closed while the file went, and opened hours later."""
    clock = [1000.0]
    monkeypatch.setattr(bambu.time, 'time', lambda: clock[0])
    put = bambu.Files.put

    def slow(self, name, content):
        put(self, name, content)
        clock[0] += 7200
    monkeypatch.setattr(bambu.Files, 'put', slow)
    printer = make(started())
    with pytest.raises(CouldNotSend, match='too long'):
        printer.print(ID, 'Bracket', 1, b'content', 1240.0)
    assert not printer.client.asked


def test_the_printer_is_asked_not_remembered(files):
    """It was free before the Mac slept. Another Mac has used it since."""
    printer = make(started())
    printer.client.really = 'RUNNING'
    before = dict(files)
    with pytest.raises(CouldNotSend, match='busy'):
        printer.print(ID, 'Bracket', 1, b'content', SOON)
    assert files == before and not printer.client.asked


def test_a_printer_that_says_nothing_gets_nothing(files, monkeypatch):
    monkeypatch.setattr(bambu, 'ANSWER_WITHIN', .05)
    printer = make()
    monkeypatch.setattr(printer, '_ask_status', lambda: None)
    with pytest.raises(CouldNotSend, match='not answering'):
        printer.print(ID, 'Bracket', 1, b'content', SOON)


def test_odd_messages_do_no_harm():
    printer = make()
    for payload in ('{}', 'nonsense', '[]', '{"print": {"ams": 3}}',
                    json.dumps({'print': {'gcode_state': 'RUNNING', 'mc_percent': 300, 'mc_remaining_time': -5}})):
        printer.hear(payload)
    fresh = Printer({'id': 7, 'ip_address': 'x', 'access_code': 'x'}, {}, lambda: None)
    fresh.hear(json.dumps({'print': {'gcode_file': f'gpro-{ID}.gcode.3mf'}}))
    printer.state['ams'] = AMS
    assert (printer.status()['percent'], printer.status()['minutes_left']) == (100, 0)


# --- What the printer says ---

def test_how_a_print_ended_is_told_with_its_id():
    printer = make()
    printer.hear(json.dumps({'print': started()}))
    printer.hear(json.dumps({'print': {'gcode_state': 'FAILED', 'gcode_file': ''}}))    # as it does
    status = printer.status()
    assert (status['state'], status['ended'], status['print_id']) == ('free', 'failed', ID)


def test_a_print_that_ended_unseen_is_told_by_its_name():
    """As the A1 said it after R02: finished, and the file's name gone."""
    status = make(gcode_state='FINISH', gcode_file='', subtask_name='R02 Middle raceway').status()
    assert (status['ended'], status['print_id'], status['part_name']) == ('done', None, 'R02 Middle raceway')
    assert make(subtask_name='R02 Middle raceway').status()['part_name'] is None    # nothing has ended


def test_a_print_started_some_other_way_is_not_taken_for_ours():
    printer = make()
    printer.hear(json.dumps({'print': started()}))
    printer.hear(json.dumps({'print': {'gcode_state': 'RUNNING', 'gcode_file': 'mine.3mf'}}))
    assert printer.status()['print_id'] is None


def test_a_change_to_one_slot_leaves_the_others():
    state = merge({'ams': AMS}, {'ams': {'ams': [{'id': '0', 'tray': [{'id': '1'}]}]}})
    assert [spool['id'] for spool in words.spools(state)] == [0, 3]


def test_spools():
    red, black, unknown = words.spools({'ams': AMS})
    assert red == {'id': 0, 'name': 'Slot 1: PLA Basic', 'type': 'PLA', 'color': '9D2235'}
    assert black['color'] == '000000'
    assert unknown == {'id': 3, 'name': 'Slot 4', 'type': None, 'color': None}
    assert words.spools({})[0]['id'] == words.OUTSIDE_SPOOL


def test_the_steps_to_tick_off():
    said = lambda step, layer=0: words.stage({'stg_cur': step, 'layer_num': layer})  # noqa: E731
    # In the order an A1 did them. It finds its position again after cleaning: GPRO keeps the tick
    assert [said(step) for step in (2, 13, 24, 4, 3, 14, 13)] == [
        'warm', 'warm', 'load', 'load', 'clean', 'clean', 'warm']
    assert said(0) is None and said(0, 1) == 'print' and said(14, 5) == 'print'


def test_what_went_wrong_on_29_december_in_words():
    """What a real A1 said, and what someone in the lab is told."""
    jam = words.problem({'print_error': 302022676, 'hms': [{'attr': 318709760, 'code': 131079},
                                                           {'attr': 301994240, 'code': 131074}]})
    assert jam['problem'] == 'The filament in slot 2 is tangled or stuck.' and jam['code'] == '1200-8014'
    clog = words.problem({'print_error': 0x12008016, 'hms': [{'attr': 301998848, 'code': 131078}]})
    assert clog['problem'].startswith('The filament in slot 4 is not coming out')
    cold = words.problem({'print_error': 0x03008008})
    assert 'right temperature' in cold['problem'] and "Don't touch the nozzle" in cold['fix']
    assert not cold['urgent']


def test_other_problems():
    assert words.problem({'print_error': 0, 'hms': [{'attr': 301994240, 'code': 131074}]}) == {}
    unknown = words.problem({'print_error': 0x03000001})
    assert unknown['code'] == '0300-0001' and 'screen' in unknown['fix']
    fire = words.problem({'print_error': 0x0300806E})
    assert fire['urgent'] and 'Switch the printer off' in fire['fix']
    for code, (what, fix) in words._ERRORS.items():
        assert re.fullmatch('[0-9A-F]{4}-[0-9A-F]{4}', code)
        assert what.endswith('.') and fix.endswith('.') and len(what) < 300 and len(fix) < 300


def test_a_different_printer_gets_no_access_code(monkeypatch):
    printer = make()
    printer.client, printer.online = None, False
    printer.details['serial_number'] = 'ANOTHER'
    monkeypatch.setattr(bambu.ssl, 'get_server_certificate', lambda *_, **__: 'pem')
    monkeypatch.setattr(bambu.subprocess, 'run',
                        lambda *_, **__: type('Done', (), {'stdout': 'subject=CN=SERIAL'}))
    with pytest.raises(bambu.WrongPrinter, match='SERIAL, and GPRO has ANOTHER'):
        printer.certificate()
    printer.details['serial_number'] = 'SERIAL'
    printer.known['SERIAL'] = 'the mark it had before'
    monkeypatch.setattr(bambu.ssl, 'PEM_cert_to_DER_cert', lambda pem: b'new')
    with pytest.raises(bambu.WrongPrinter, match='same one as before'):
        printer.certificate()


# --- Talking to GPRO ---

class PretendGpro:
    def __init__(self, print=None):
        self.said, self.print = [], print

    def check_in(self, **said):
        self.said.append(said)
        handed, self.print = self.print, None
        return {'version': 'v', 'print': handed,
                'printers': [{'id': 7, 'ip_address': '10.0.0.9', 'access_code': 'x'}]}

    def file(self, print_id):
        return b'content'


class PretendPrinter:
    fails = None

    def __init__(self, details, known, remember):
        self.details, self.sending, self.sent = details, False, []

    def connect(self): pass
    def close(self): pass
    def status(self): return {'printer_id': 7, 'state': 'free'}

    def print(self, *args):
        self.sent.append(args)
        if self.fails:
            raise self.fails


@pytest.mark.parametrize('fails,state', [
    (None, 'printing'), (CouldNotSend('busy'), 'failed'), (MayHaveStarted('?'), 'unknown'),
    (RuntimeError('a bug'), 'unknown')])
def test_a_print_is_handed_on_and_reported(tmp_path, monkeypatch, fails, state):
    monkeypatch.setattr(PretendPrinter, 'fails', fails)
    gpro = PretendGpro()
    helper = Helper(gpro, tmp_path / 'helper', PretendPrinter)
    helper.turn()
    gpro.print = {'id': ID, 'printer_id': 7, 'part_name': 'Bracket', 'spool': 1}
    helper.turn()
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and '_send' in thread.name:
            thread.join(5)
    helper.turn()
    helper.turn()
    assert [sent[:4] for sent in helper.printers[7].sent] == [(ID, 'Bracket', 1, b'content')]
    assert [report['state'] for report in gpro.said[2]['reports']] == [state]
    assert not gpro.said[3]['reports']      # said once


def settle():
    for thread in threading.enumerate():
        if '_send' in thread.name:
            thread.join(5)


def test_a_print_handed_over_again_is_not_sent_again(tmp_path):
    """GPRO was restarted, and forgot that it had handed it over."""
    gpro = PretendGpro()
    helper = Helper(gpro, tmp_path, PretendPrinter)
    helper.turn()
    job = {'id': ID, 'printer_id': 7, 'part_name': 'Bracket', 'spool': 1}
    for _ in range(2):
        gpro.print = job
        helper.turn()
        settle()
    helper.turn()
    assert len(helper.printers[7].sent) == 1
    assert [report['state'] for report in gpro.said[-1]['reports']] == ['printing']
    # Nor is another, while one is on its way
    helper.printers[7].sending = True
    gpro.print = {**job, 'id': 'other'}
    helper.turn()
    assert len(helper.printers[7].sent) == 1 and helper.reports[-1]['state'] == 'failed'


def test_after_a_sleep_it_connects_afresh(tmp_path):
    helper = Helper(PretendGpro(), tmp_path, PretendPrinter)
    helper.turn()
    before = helper.printers[7]
    helper.turn()
    assert helper.printers[7] is before
    helper.clock -= 3600
    helper.turn()
    assert helper.printers[7] is not before


def test_the_key_only_goes_over_https():
    with pytest.raises(ValueError):
        Gpro('http://gpro.example.com', 'key')
    assert Gpro('http://localhost:5001/', 'key').url == 'http://localhost:5001'


# --- Updating itself ---

@pytest.fixture
def installed(tmp_path):
    """A helper's home, as install.sh leaves it, running a version called old."""
    (tmp_path / 'versions' / 'old').mkdir(parents=True)
    (tmp_path / 'lib').mkdir()
    (tmp_path / 'current').symlink_to('versions/old')
    return tmp_path


class HasProgram:
    def __init__(self, content): self.content = content
    def program(self): return self.content


def test_it_updates_itself(installed):
    program = PrintHelperService.program()
    ours = Updates(installed)
    ours.working()
    assert (installed / 'current' / 'good').exists()
    assert not ours.get('old', None)        # it has that one
    assert ours.get(program['version'], HasProgram(program['content']))
    assert (installed / 'current').resolve().name == program['version']
    assert (installed / 'previous').resolve().name == 'old'
    assert not (installed / 'current' / 'good').exists()    # not until it checks in


@pytest.mark.parametrize('content', [b'half a zi', None])
def test_a_program_that_does_not_work_is_not_used(installed, content, monkeypatch):
    program = PrintHelperService.program()
    if content is None:     # whole, but it can't start
        content = program['content']
        monkeypatch.setattr(updates.sys, 'executable', '/usr/bin/false')
    ours = Updates(installed)
    assert not ours.get(program['version'], HasProgram(content))
    assert (installed / 'current').resolve().name == 'old'
    assert not ours.get(program['version'], None)       # and not asked for again and again


def test_no_answer_is_not_the_versions_fault(installed):
    program = PrintHelperService.program()

    class Down:
        def program(self): raise GproError('busy')
    ours = Updates(installed)
    assert not ours.get(program['version'], Down())
    ours.not_before = 0
    assert ours.get(program['version'], HasProgram(program['content']))


def test_a_helper_gpro_refuses_gets_the_version_gpro_has(installed):
    """GPRO went back to an older version, which doesn't know what this one says."""
    program = PrintHelperService.program()

    class Older(HasProgram):
        def check_in(self, **said):
            error = GproError('printers.0.new_thing: not permitted')
            error.refused = True
            raise error
    ours = Updates(installed)
    assert Helper(Older(program['content']), installed, PretendPrinter, updates=ours).turn()
    assert (installed / 'current').resolve().name == program['version']


def test_a_version_that_failed_before_is_left_alone(installed):
    (installed / 'bad').write_text('worse\n')
    assert not Updates(installed).get('worse', None)
