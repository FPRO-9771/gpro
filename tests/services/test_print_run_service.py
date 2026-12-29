"""Prints sent to the printers: the list, the helper's check-ins, and what can't happen twice."""
from datetime import timedelta

import pytest

from scripts.try_slicer import cube
from web.models import Printer, PrintedPart, PrintRun
from web.extensions import db
from web.ops import SOURCE_HELPER, SOURCE_WEB, OpConflict, OpDenied, OpInvalid, run_op
from web.ops.core import OpContext
from web.services import print_run_service as service
from web.services.print_service import PrintService
from web.services.slicer_client import SlicerClient

WEB = OpContext(source=SOURCE_WEB, actor='Sam')
HELPER = OpContext(source=SOURCE_HELPER)
SPOOLS = [{'id': 0, 'name': 'Slot 1: PLA', 'type': 'PLA', 'color': 'FF0000'},
          {'id': 1, 'name': 'Slot 2: PETG', 'type': 'PETG', 'color': None},
          {'id': 2, 'name': 'Slot 3', 'type': None, 'color': None}]


@pytest.fixture
def lab(app, season, category, tmp_path, monkeypatch):
    """A part to print and a printer, with a slicer that is stood in for."""
    service.forget()
    monkeypatch.setenv('PRINT_FILES_DIR', str(tmp_path / 'prints'))
    monkeypatch.setattr(SlicerClient, 'slice', staticmethod(
        lambda model, **_: {'file': b'PK print file', 'seconds': 1440, 'grams': 6.4}))
    part = PrintedPart(name='Bracket', season_id=season.id, category_id=category.id, document_id='d',
                       workspace_id='w', element_id='e', onshape_part_id='p', **PrintService._keep(cube()))
    printer = Printer(name='Lab A1', ip_address='10.0.0.9', access_code='secret')
    db.session.add_all([part, printer])
    db.session.commit()
    yield part, printer
    service.forget()


def test_two_printers_with_two_jobs(lab):
    """Each has its own print, and one jamming doesn't touch the other."""
    part, first = lab
    second = Printer(name='Second A1', ip_address='10.0.0.10', access_code='secret')
    db.session.add(second)
    db.session.commit()

    def say(*reports, first_is=None, second_is=None):
        return run_op('check_in_print_helper', {'helper': 'one', 'reports': list(reports), 'printers': [
            {'printer_id': printer.id, 'state': 'free', 'spools': SPOOLS, **(status or {})}
            for printer, status in ((first, first_is), (second, second_is))]}, HELPER).print
    say()
    one, two = send(lab), send((part, second), copies=2)    # the same part, on both
    jobs = [say(), say()]
    assert [(job.id, job.printer_id) for job in jobs] == [(one.id, first.id), (two.id, second.id)]
    say(*({'print_id': run.id, 'state': 'printing'} for run in (one, two)),
        first_is={'state': 'paused', 'print_id': one.id, 'problem': 'Slot 1 is stuck'},
        second_is={'state': 'printing', 'print_id': two.id, 'percent': 60})
    shown = {printer.name: printer for printer in run_op('list_printer_status', {}, WEB).printers}
    assert shown['Lab A1'].problem == 'Slot 1 is stuck' and shown['Lab A1'].run.id == one.id
    assert shown['Second A1'].percent == 60 and shown['Second A1'].problem is None
    say(first_is={'state': 'paused', 'print_id': one.id}, second_is={'print_id': two.id, 'ended': 'done'})
    assert (state(one).state, state(two).state) == ('printing', 'done')
    done = run_op('list_printer_status', {}, OpContext(source=SOURCE_WEB, actor='Alex')).printers[1]
    assert done.run is None and done.last.id == two.id and not done.last.mine


def test_the_printers_page_and_the_menu(lab, client, app):
    html = client.get('/').get_data(as_text=True)
    assert 'id="printer-nav"' in html
    assert 'Lab A1' in client.get('/prints/printers').get_data(as_text=True)
    service.PrinterService.delete(lab[1].id)
    assert 'id="printer-nav"' not in client.get('/').get_data(as_text=True)


def check_in(printer=None, helper='one', reports=(), **status):
    printers = [{'printer_id': printer.id, 'state': 'free', 'spools': SPOOLS, **status}] if printer else []
    return run_op('check_in_print_helper',
                  {'helper': helper, 'printers': printers, 'reports': list(reports)}, HELPER)


def send(lab, **fields):
    part, printer = lab
    return run_op('send_print', {'id': part.id, 'printer_id': printer.id, 'spool': 0,
                                 'bed_clear': True, **fields}, WEB)


def state(run):
    return run_op('get_print_run', {'print_id': run.id}, WEB)


def test_a_print_from_start_to_finish(lab):
    printer = lab[1]
    assert check_in(printer).print is None
    run = send(lab)
    assert run.state == 'waiting' and run.sent_by == 'Sam'
    job = check_in(printer).print
    assert (job.id, job.spool, job.part_name) == (run.id, 0, 'Bracket')
    assert run_op('get_print_run_file', {'print_id': run.id}, HELPER).content == b'PK print file'
    assert check_in(printer).print is None      # handed over only once
    check_in(printer, state='printing', print_id=run.id, percent=0,
             reports=[{'print_id': run.id, 'state': 'printing'}])
    check_in(printer, state='printing', print_id=run.id, percent=42, minutes_left=10, step='Printing')
    now = state(run)
    assert (now.state, now.percent, now.minutes_left) == ('printing', 42, 10)
    check_in(printer, state='paused', print_id=run.id, problem='Slot 1 is stuck')
    assert state(run).paused and state(run).problem == 'Slot 1 is stuck'
    check_in(printer, print_id=run.id, ended='done')
    assert state(run).state == 'done'
    assert send(lab).state == 'waiting'


def test_a_busy_or_missing_printer_is_refused(lab):
    printer = lab[1]
    with pytest.raises(OpConflict, match='cannot reach'):
        send(lab)
    check_in(printer, state='printing')
    with pytest.raises(OpConflict, match='busy'):
        send(lab)
    check_in(printer)
    send(lab)
    with pytest.raises(OpConflict, match='busy with Bracket, sent by Sam'):
        send(lab)
    assert PrintRun.query.count() == 1


def test_the_bed_and_the_filament_are_checked(lab):
    check_in(lab[1])
    with pytest.raises(OpInvalid, match='bed'):
        send(lab, bed_clear=False)
    with pytest.raises(OpInvalid, match='PETG'):
        send(lab, spool=1)
    with pytest.raises(OpInvalid, match='no longer'):
        send(lab, spool=3)
    assert send(lab, spool=2).state == 'waiting'    # a spool the printer can't name is for a person to know


def test_a_print_nobody_took_never_starts_later(lab):
    check_in(lab[1])
    run = send(lab)
    db.session.get(PrintRun, run.id).changed_at -= service.WAIT_FOR + timedelta(seconds=1)
    db.session.commit()
    assert check_in(lab[1]).print is None
    assert state(run).state == 'expired'


def test_a_print_is_never_handed_over_again(lab):
    check_in(lab[1])
    run = send(lab)
    check_in(lab[1])
    db.session.get(PrintRun, run.id).changed_at -= service.SEND_FOR + timedelta(seconds=1)
    db.session.commit()
    assert check_in(lab[1]).print is None
    assert state(run).state == 'unknown'


def test_one_helper_is_in_charge_until_it_goes_quiet(lab, monkeypatch):
    printer = lab[1]
    assert check_in(printer).in_charge
    send(lab)
    other = check_in(helper='two')
    assert not other.in_charge and other.print is None and other.printers == []
    clock = service.time.monotonic() + service.IN_CHARGE_FOR + 1
    monkeypatch.setattr(service.time, 'monotonic', lambda: clock)
    assert check_in(helper='two').print
    assert not check_in(printer).in_charge


@pytest.mark.parametrize('status,ended', [
    ({'ended': 'failed'}, 'failed'), ({}, 'unknown'), ({'state': 'offline'}, 'printing')])
def test_how_a_print_ends(lab, status, ended):
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    check_in(printer)
    check_in(reports=[{'print_id': run.id, 'state': 'printing'}])
    check_in(printer, **{'print_id': run.id if status.get('ended') else None, **status})
    assert state(run).state == ended


def test_taking_a_print_back(lab):
    check_in(lab[1])
    run = run_op('cancel_print', {'print_id': send(lab).id}, WEB)
    assert run.state == 'cancelled' and check_in(lab[1]).print is None
    run = send(lab)
    check_in(lab[1])
    with pytest.raises(OpConflict, match='Stop on the printer'):
        run_op('cancel_print', {'print_id': run.id}, WEB)


def test_deleting_the_part_and_printer_keeps_the_record(lab):
    check_in(lab[1])
    run = send(lab)
    PrintService.delete(lab[0].id)
    service.PrinterService.delete(lab[1].id)
    assert state(run).part_name == 'Bracket'


# --- Who may do what ---

def test_only_the_helper_may_check_in(lab):
    for name in ('check_in_print_helper', 'get_print_run_file'):
        with pytest.raises(OpDenied):
            run_op(name, {}, WEB)
    with pytest.raises(OpDenied):
        run_op('list_printers', {}, HELPER)


def test_the_helper_needs_its_key(app, lab, client):
    url, said = '/helper/ops/check_in_print_helper', {'helper': 'one'}
    assert client.post(url, json=said, headers={'Authorization': 'Bearer '}).status_code == 401  # none set
    app.config['PRINT_HELPER_KEY'] = 'the key'
    assert client.post(url, json=said).status_code == 401      # signed in as a mentor is not enough
    right = {'Authorization': 'Bearer the key'}
    assert client.post(url, json=said, headers=right).get_json()['data']['in_charge'] is True
    assert client.post('/helper/ops/list_users', json={}, headers=right).status_code == 403


def test_status_never_shows_the_access_code(lab):
    check_in(lab[1])
    assert 'secret' not in run_op('list_printer_status', {}, WEB).model_dump_json()


def test_the_page_offers_a_print_under_way(lab, client):
    assert 'on Lab A1 now' not in client.get(f'/prints/{lab[0].id}').get_data(as_text=True)
    check_in(lab[1])
    send(lab)
    assert 'on Lab A1 now' in client.get(f'/prints/{lab[0].id}').get_data(as_text=True)
