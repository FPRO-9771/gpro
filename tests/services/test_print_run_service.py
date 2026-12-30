"""Prints sent to the printers: the list, the helper's check-ins, and what can't happen twice."""
from datetime import timedelta

import pytest

from scripts.try_slicer import cube
from web.models import Printer, PrintedPart, PrintHelper, PrintRun
from web.extensions import db
from web.ops import HELPER_OPS, SOURCE_HELPER, SOURCE_WEB, OpConflict, OpDenied, OpInvalid, run_op
from web.ops.core import OpContext
from web.services import print_run_service as service
from web.services.print_helper_service import PrintHelperService
from web.services.print_service import PrintService
from web.services.slicer_client import SlicerClient

WEB = OpContext(source=SOURCE_WEB, actor='Sam')


def as_helper(name='one'):
    """The context of a helper called ``name``, set up if it isn't yet."""
    helper = PrintHelper.query.filter_by(computer=name).first()
    id = helper.id if helper else PrintHelperService.enroll(PrintHelperService.setup_code('Pat'), name)['id']
    return OpContext(source=SOURCE_HELPER, actor=id)


SPOOLS = [{'id': 0, 'name': 'Slot 1: PLA', 'type': 'PLA', 'color': 'FF0000'},
          {'id': 1, 'name': 'Slot 2: PETG', 'type': 'PETG', 'color': None},
          {'id': 2, 'name': 'Slot 3', 'type': None, 'color': None}]


@pytest.fixture
def lab(app, project, category, tmp_path, monkeypatch):
    """A part to print and a printer, with a slicer that is stood in for."""
    service.forget()
    monkeypatch.setenv('PRINT_FILES_DIR', str(tmp_path / 'prints'))
    monkeypatch.setattr(SlicerClient, 'slice', staticmethod(
        lambda model, **_: {'file': b'PK print file', 'seconds': 1440, 'grams': 6.4}))
    part = PrintedPart(name='Bracket', project_id=project.id, category_id=category.id, document_id='d',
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
        return run_op('check_in_print_helper', {'reports': list(reports), 'printers': [
            {'printer_id': printer.id, 'state': 'free', 'spools': SPOOLS, **(status or {})}
            for printer, status in ((first, first_is), (second, second_is))]}, as_helper()).print
    say()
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
    """A helper says how a printer is, twice: it is only listened to once the printer is its own."""
    printers = [{'printer_id': printer.id, 'state': 'free', 'spools': SPOOLS, **status}] if printer else []
    if printer and printer.id not in service._charge:
        run_op('check_in_print_helper', {}, as_helper(helper))
    return run_op('check_in_print_helper', {'printers': printers, 'reports': list(reports)}, as_helper(helper))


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
    assert run_op('get_print_run_file', {'print_id': run.id}, as_helper()).content == b'PK print file'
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


def test_a_print_from_before_a_restart_is_not_handed_over(lab, monkeypatch):
    """The GPRO before may have done that already."""
    check_in(lab[1])
    run = send(lab)
    monkeypatch.setattr(service, '_started', service._now() + timedelta(seconds=1))
    assert check_in(lab[1]).print is None
    assert state(run).state == 'unknown'


def test_a_print_is_never_handed_over_again(lab):
    check_in(lab[1])
    run = send(lab)
    check_in(lab[1])
    db.session.get(PrintRun, run.id).changed_at -= service.SEND_FOR + timedelta(seconds=1)
    db.session.commit()
    assert check_in(lab[1]).print is None
    assert state(run).state == 'unknown'


@pytest.fixture
def clock(monkeypatch):
    """Time that only passes when told to: clock(30) is half a minute."""
    now = [service.time.monotonic()]
    monkeypatch.setattr(service.time, 'monotonic', lambda: now[0])

    def wait(seconds):
        now[0] += seconds
    return wait


def test_a_printer_is_one_macs_until_it_goes_quiet(lab, clock):
    printer = lab[1]
    assert check_in(printer).printers
    assert not check_in(helper='two').printers
    send(lab)
    assert check_in(helper='two').print is None
    clock(service.QUIET_FOR + 1)        # it went to sleep
    assert check_in(helper='two').printers and not check_in(helper='one').printers
    assert check_in(printer, helper='two').print


def test_a_mac_that_cannot_reach_the_printer_gives_it_up(lab, clock):
    """And each of the others gets a go, not the same two in turn."""
    printer, had = lab[1], []
    for _ in range(60):
        for name in ('one', 'two', 'three'):
            if check_in(printer, helper=name, state='offline').printers and had[-1:] != [name]:
                had.append(name)
        clock(3)
    assert set(had[:3]) == {'one', 'two', 'three'} and had[3:6] == had[:3]
    # One that can reach it keeps it
    keeper = had[-1]
    for _ in range(30):
        for name in ('one', 'two', 'three'):
            got = check_in(printer, helper=name, state='free' if name == keeper else 'offline').printers
            assert bool(got) == (name == keeper)
        clock(3)


def test_another_mac_picks_up_a_print_when_the_first_goes_to_sleep(lab, clock):
    """Even one that was still being sent, as far as GPRO knew."""
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    assert check_in(printer).print
    clock(service.QUIET_FOR + 1)
    check_in(helper='two')
    check_in(printer, helper='two', state='printing', print_id=run.id, percent=30)
    assert (state(run).state, state(run).percent) == ('printing', 30)
    assert check_in(printer, helper='two', state='printing', print_id=run.id).print is None


def test_steps_stay_ticked_and_the_bar_is_only_the_printing(lab, monkeypatch):
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    check_in(printer)
    check_in(reports=[{'print_id': run.id, 'state': 'printing'}])
    monkeypatch.setattr(PrintService, 'percent_before_printing', staticmethod(lambda name: 34))

    def now(**status):
        check_in(printer, state='printing', print_id=run.id, **status)
        shown = run_op('list_printer_status', {}, WEB).printers[0]
        assert (shown.stage, shown.percent) == (state(run).stage, state(run).percent)
        return shown.stage, shown.percent
    assert now(stage='warm', percent=0) == ('warm', 0)
    assert now(stage='clean', percent=9)[0] == 'clean'
    assert now(stage='warm', percent=30)[0] == 'clean'     # finding its position again
    assert now(percent=34)[0] == 'clean'                   # it didn't say
    assert now(stage='print', percent=34, layer=1, layers=84) == ('print', 0)
    assert now(stage='print', percent=67) == ('print', 50)
    assert now(stage='print', percent=100) == ('print', 100)


def test_what_is_wrong_and_what_to_do(lab):
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    check_in(printer)
    check_in(reports=[{'print_id': run.id, 'state': 'printing'}])
    trouble = {'problem': 'The nozzle is clogged.', 'fix': 'Clean it.', 'code': '0300-8016'}
    check_in(printer, state='paused', print_id=run.id, **trouble)
    for shown in (state(run), run_op('list_printer_status', {}, WEB).printers[0]):
        assert (shown.problem, shown.fix, shown.code) == tuple(trouble.values()) and not shown.urgent
    # Stopped, the printer says nothing more, but whoever sent it still wants to know why
    check_in(printer, print_id=run.id, ended='failed')
    assert state(run).problem == 'It was stopped at the printer. The nozzle is clogged.'


def test_what_was_put_right_is_not_blamed(lab):
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    check_in(printer)
    check_in(reports=[{'print_id': run.id, 'state': 'printing'}])
    check_in(printer, state='paused', print_id=run.id, problem='The nozzle is clogged.')
    check_in(printer, state='printing', print_id=run.id)
    check_in(printer, print_id=run.id, ended='failed')
    assert state(run).problem == 'It was stopped at the printer.'


def test_a_mac_with_the_old_helper_is_still_understood(lab):
    """It gets the new one by itself, but not in the middle of a print."""
    check_in(lab[1], state='printing', percent=40)
    shown = run_op('list_printer_status', {}, WEB).printers[0]
    assert (shown.stage, shown.percent) == (None, 40)


def test_wrong_details_are_for_a_mentor(lab, clock):
    check_in(lab[1], state='offline')
    clock(service.OUT_OF_REACH_FOR + 1)
    check_in(lab[1], state='offline', wrong_details=True, problem='It refused the access code.')
    assert run_op('list_printer_status', {}, WEB).printers[0].trouble == 'details'


@pytest.mark.parametrize('status,ended', [
    ({'ended': 'done', 'part_name': 'Bracket'}, 'done'),
    ({'ended': 'failed', 'part_name': 'Bracket'}, 'failed'),
    ({'ended': 'done', 'part_name': 'Gear'}, 'unknown'),                        # someone printed since
    ({'ended': 'done', 'part_name': 'Bracket', 'print_id': 'another'}, 'unknown'),  # so did GPRO
    ({'ended': 'done'}, 'unknown'),
    ({}, 'unknown')])                                                           # switched off and on
def test_a_print_that_ended_while_every_mac_was_off(lab, clock, status, ended):
    printer = lab[1]
    check_in(printer)
    run = send(lab)
    check_in(printer)
    check_in(printer, state='printing', print_id=run.id, reports=[{'print_id': run.id, 'state': 'printing'}])
    clock(8 * 3600)
    assert state(run).state == 'printing' and run_op('list_printer_status', {}, WEB).printers[0].trouble == 'computer'
    check_in(helper='two')
    check_in(printer, helper='two', state='offline')        # still connecting
    assert state(run).state == 'printing'
    check_in(printer, helper='two', **status)
    assert state(run).state == ended


def test_where_the_trouble_is(lab, clock):
    printer = lab[1]

    def trouble():
        return run_op('list_printer_status', {}, WEB).printers[0].trouble
    assert trouble() == 'computer'
    check_in(printer, state='offline')
    clock(service.OUT_OF_REACH_FOR + 1)
    check_in(printer, state='offline', problem='It is not answering.')
    assert trouble() == 'printer'
    check_in(printer)
    assert trouble() is None
    clock(service.QUIET_FOR + service.FRESH_FOR)
    assert trouble() == 'computer'
    printer.ip_address = None
    db.session.commit()
    check_in()
    assert trouble() == 'settings'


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
    shown = lambda: run_op('list_printer_status', {}, WEB).printers[0].run  # noqa: E731
    assert (shown().printed_part_id, shown().onshape_url) == (lab[0].id, lab[0].url)
    PrintService.delete(lab[0].id)
    assert (shown().printed_part_id, shown().onshape_url) == (None, None)
    service.PrinterService.delete(lab[1].id)
    assert (state(run).part_name, state(run).state) == ('Bracket', 'unknown')     # not printing for ever


# --- Who may do what ---

def test_only_the_helper_may_check_in(lab):
    for name in HELPER_OPS:
        with pytest.raises(OpDenied):
            run_op(name, {}, WEB)
    with pytest.raises(OpDenied):
        run_op('list_printers', {}, as_helper())


def test_a_mac_is_set_up_with_a_code_and_can_be_stopped(app, lab, client, anon_client, monkeypatch):
    call = lambda op, said, key='': anon_client.post(  # noqa: E731
        f'/helper/ops/{op}', json=said, headers={'Authorization': f'Bearer {key}'})
    code = client.post('/api/ops/start_print_helper_setup', json={}).get_json()['data']['code']
    assert call('enroll_print_helper', {'code': 'x' + code, 'computer': 'Lab 1'}).status_code == 400
    me = call('enroll_print_helper', {'code': code, 'computer': 'Lab 1'}).get_json()['data']
    assert call('check_in_print_helper', {}).status_code == 401
    assert call('check_in_print_helper', {}, 'wrong').status_code == 401
    assert len(call('check_in_print_helper', {}, me['key']).get_json()['data']['printers']) == 1
    assert call('get_onshape_usage', {}, me['key']).status_code == 403
    helper, = run_op('list_print_helpers', {}, WEB).helpers
    assert (helper.computer, helper.on, helper.set_up_by) == ('Lab 1', True, 'Test Mentor')

    # Set up again, it is the same Mac with a new key
    again = call('enroll_print_helper', {'code': code, 'computer': 'Lab One', 'helper_id': me['id']}).get_json()['data']
    assert again['id'] == me['id'] and PrintHelper.query.count() == 1
    assert call('check_in_print_helper', {}, me['key']).status_code == 401
    client.post(f'/settings/print-helpers/{me["id"]}/delete')
    assert call('check_in_print_helper', {}, again['key']).status_code == 401

    monkeypatch.setattr(PrintHelperService, 'CODE_HOURS', -1)
    assert 'too old' in call('enroll_print_helper', {'code': code, 'computer': 'Lab 2'}).get_json()['message']


def test_only_a_mentor_sets_up_macs(lab):
    for name, params in (('start_print_helper_setup', {}), ('delete_print_helper', {'helper_id': 'x'})):
        with pytest.raises(OpDenied, match='mentor'):
            run_op(name, params, WEB)


def test_the_scripts(anon_client):
    script = anon_client.get('/helper/install', base_url='https://gpro.example').get_data(as_text=True)
    assert "URL='https://gpro.example'" in script and '@GPRO_URL@' not in script
    assert anon_client.get('/helper/remove', base_url='https://gpro.example').status_code == 200
    assert anon_client.get('/helper/install', base_url='http://gpro.example').status_code == 400
    assert anon_client.get('/helper/other').status_code == 404


def test_checking_in_does_not_save_the_database_every_time(lab):
    check_in(lab[1])
    changes = []
    db.event.listen(db.session, 'after_flush', lambda *_: changes.append(1))
    for _ in range(5):
        check_in(lab[1], state='printing', percent=3)
    assert not changes


def test_status_never_shows_the_access_code(lab):
    check_in(lab[1])
    assert 'secret' not in run_op('list_printer_status', {}, WEB).model_dump_json()


def test_the_page_offers_a_print_under_way(lab, client):
    page = lambda: client.get(f'/prints/{lab[0].id}').get_data(as_text=True)  # noqa: E731
    assert f'data-running="{lab[0].id}" hidden' in page()
    check_in(lab[1])
    send(lab)
    assert f'data-running="{lab[0].id}" >' in page() and 'Lab A1</span> now' in page()
