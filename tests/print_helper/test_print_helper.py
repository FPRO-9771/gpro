"""The print helper, against a pretend printer and a pretend GPRO."""
import json
import threading

import pytest

from print_helper import bambu, updates, words
from print_helper.bambu import CouldNotSend, MayHaveStarted, Printer, merge
from print_helper.helper import Gpro, Helper
from print_helper.updates import Updates
from web.services.print_helper_service import PrintHelperService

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

    def publish(self, topic, payload, qos):
        assert qos == 0
        self.asked.append(json.loads(payload))
        for answer in self.answers:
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
    printer.print(ID, 'Bracket', 1, b'content')
    assert files == {'mine.3mf': b'', f'gpro-{ID}.gcode.3mf': b'content'}     # only our old one went
    asked, = printer.client.asked
    assert asked['print']['ams_mapping'] == [1] and asked['print']['use_ams'] is True
    assert asked['print']['url'].endswith(f'gpro-{ID}.gcode.3mf')
    status = printer.status()
    assert (status['state'], status['print_id']) == ('printing', ID)


def test_the_spool_outside_does_not_use_the_ams(files):
    printer = make(started())
    printer.print(ID, 'Bracket', words.OUTSIDE_SPOOL, b'content')
    assert printer.client.asked[0]['print']['use_ams'] is False


@pytest.mark.parametrize('state', ['RUNNING', 'PAUSE', 'PREPARE'])
def test_nothing_goes_to_a_busy_printer(files, state):
    printer = make(gcode_state=state)
    before = dict(files)
    with pytest.raises(CouldNotSend, match='busy'):
        printer.print(ID, 'Bracket', 1, b'content')
    assert files == before and not printer.client.asked


def test_half_a_file_is_not_started(files, monkeypatch):
    monkeypatch.setattr(bambu.Files, 'size', lambda self, name: 3)
    printer = make()
    with pytest.raises(CouldNotSend, match='Only part'):
        printer.print(ID, 'Bracket', 1, b'content')
    assert not printer.client.asked


def test_a_refused_print_has_not_started(files):
    printer = make({'command': 'project_file', 'result': 'fail', 'reason': 'no card'})
    with pytest.raises(CouldNotSend, match='no card'):
        printer.print(ID, 'Bracket', 1, b'content')


def test_silence_after_the_start_may_be_a_print(files, monkeypatch):
    monkeypatch.setattr(bambu, 'START_WITHIN', .05)
    # Still saying how the last one ended is not an answer
    printer = make({'gcode_state': 'FAILED'})
    with pytest.raises(MayHaveStarted):
        printer.print(ID, 'Bracket', 1, b'content')
    assert len(printer.client.asked) == 1


def test_two_printers_do_not_wait_for_each_other(files):
    """One jams while the other prints."""
    first, second = make(started()), make(started(ID[::-1]))
    first.print(ID, 'Bracket', 0, b'one')
    second.print(ID[::-1], 'Gear', 1, b'two')
    first.hear(json.dumps({'print': {'gcode_state': 'PAUSE', 'print_error': 0x12008014}}))
    assert (first.status()['state'], second.status()['state']) == ('paused', 'printing')
    assert second.status()['print_id'] == ID[::-1] and second.status()['problem'] is None


# --- What the printer says ---

def test_how_a_print_ended_is_told_with_its_id():
    printer = make()
    printer.hear(json.dumps({'print': started()}))
    printer.hear(json.dumps({'print': {'gcode_state': 'FAILED', 'gcode_file': ''}}))    # as it does
    status = printer.status()
    assert (status['state'], status['ended'], status['print_id']) == ('free', 'failed', ID)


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


def test_the_jam_of_29_december_in_words():
    state = {'print_error': 302022676, 'hms': [{'attr': 318709760, 'code': 131079},
                                               {'attr': 301994240, 'code': 131074}]}
    assert words.problem(state).startswith('The filament in slot 2 is tangled or stuck')
    assert "can't tell which filament" in words.problem({'print_error': 302022676})
    clog = {'print_error': 0x12008016, 'hms': [{'attr': 301998848, 'code': 131078}]}
    assert words.problem(clog).startswith('The filament in slot 4 is not coming out')
    assert 'code 0300-0001' in words.problem({'print_error': 0x03000001})
    assert words.problem({'print_error': 0, 'hms': state['hms']}) is None


def test_a_different_printer_gets_no_access_code(monkeypatch):
    printer = make()
    printer.client, printer.online = None, False
    printer.details['serial_number'] = 'ANOTHER'
    monkeypatch.setattr(bambu.ssl, 'get_server_certificate', lambda *_, **__: 'pem')
    monkeypatch.setattr(bambu.subprocess, 'run',
                        lambda *_, **__: type('Done', (), {'stdout': 'subject=CN=SERIAL'}))
    with pytest.raises(bambu.WrongPrinter, match='different one'):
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
    assert helper.printers[7].sent == [(ID, 'Bracket', 1, b'content')]
    assert [report['state'] for report in gpro.said[2]['reports']] == [state]
    assert not gpro.said[3]['reports']      # said once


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


def test_a_version_that_failed_before_is_left_alone(installed):
    (installed / 'bad').write_text('worse\n')
    assert not Updates(installed).get('worse', None)
