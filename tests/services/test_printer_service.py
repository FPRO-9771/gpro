"""The team's 3D printers: keeping them, who may, and showing them to whoever prints."""
import pytest

from tests.conftest import sign_in
from tests.services.test_print_service import add, onshape  # noqa: F401
from web.models import Printer
from web.ops import (
    SOURCE_MCP, SOURCE_WEB, OpConflict, OpDenied, OpInvalid, OpNotFound, all_ops, is_allowed, run_op)
from web.ops.core import OpContext

MENTOR = OpContext(source=SOURCE_WEB, actor='Mentor', mentor=True)
STUDENT = OpContext(source=SOURCE_WEB, actor='Sam')
DETAILS = {'ip_address': '192.168.1.50', 'access_code': '12345678', 'serial_number': '03900A123'}


def create(name='Purple', **fields):
    return run_op('create_printer', {'name': name, **fields}, MENTOR)


def test_several_printers(app):
    create('Purple', ip_address=' 192.168.1.50 ', access_code='1234 5678', serial_number='03900a123')
    create('gold')
    gold, purple = run_op('list_printers', {}, STUDENT).printers
    assert (gold.name, gold.ip_address) == ('gold', None)
    assert {field: getattr(purple, field) for field in DETAILS} == DETAILS


def test_changing_one(app):
    printer, other = create(**DETAILS), create('Gold')
    changed = run_op('update_printer', {'printer_id': printer.id, 'access_code': None}, MENTOR)
    assert (changed.access_code, changed.ip_address) == (None, '192.168.1.50')
    assert run_op('update_printer', {'printer_id': printer.id, 'name': 'PURPLE'}, MENTOR).name == 'PURPLE'
    with pytest.raises(OpConflict):
        run_op('update_printer', {'printer_id': other.id, 'name': 'purple'}, MENTOR)
    run_op('delete_printer', {'printer_id': printer.id}, MENTOR)
    with pytest.raises(OpNotFound):
        run_op('delete_printer', {'printer_id': printer.id}, MENTOR)


@pytest.mark.parametrize('fields', [
    {'name': ' '}, {'ip_address': '192.168.1'}, {'ip_address': 'printer'}, {'access_code': '12-34'}])
def test_what_cannot_be_right_is_refused(app, fields):
    with pytest.raises(OpInvalid):
        create(**{'name': 'Purple', **fields})
    assert Printer.query.count() == 0


def test_only_mentors_change_printers_and_ai_sees_none(app):
    for name, params in (('create_printer', {'name': 'X'}), ('update_printer', {'printer_id': 1}),
                         ('delete_printer', {'printer_id': 1})):
        with pytest.raises(OpDenied):
            run_op(name, params, STUDENT)
    ours = [op.name for op in all_ops() if op.handler.__module__ == 'web.ops.printers']
    assert len(ours) == 4 and not any(is_allowed(name, SOURCE_MCP) for name in ours)


def test_settings_page(client, add_user, app):
    client.post('/settings/printers/create', data={'name': 'Purple', **DETAILS})
    printer = Printer.query.one()
    assert '192.168.1.50' in client.get('/settings/printers').get_data(as_text=True)
    client.post(f'/settings/printers/{printer.id}/update', data={'name': 'Gold', 'ip_address': ''})
    assert (printer.name, printer.ip_address, printer.access_code) == ('Gold', None, '12345678')
    student = app.test_client()
    sign_in(student, add_user('Sam', email='sam@example.com'))
    assert student.get('/settings/printers').status_code == 302
    assert '/settings/printers' not in student.get('/settings/').get_data(as_text=True)
    client.post(f'/settings/printers/{printer.id}/delete')
    assert Printer.query.count() == 0


def test_sending(onshape, client, add_user, app):  # noqa: F811
    page = f'/prints/{add().id}'
    student = app.test_client()
    sign_in(student, add_user('Sam', email='sam@example.com'))
    html = student.get(page).get_data(as_text=True)     # with no printers, the steps alone
    assert 'choose your printer' in html and 'data-printer' not in html
    assert '/settings/printers' not in html
    assert "Add the team's printers" in client.get(page).get_data(as_text=True)
    create(**DETAILS)
    html = student.get(page).get_data(as_text=True)
    assert 'Beta' in html and 'choose the printer above' in html and all(value in html for value in DETAILS.values())
    assert 'id="send-printer"' not in html          # nothing to choose between
    create('Gold')
    assert 'id="send-printer"' in student.get(page).get_data(as_text=True)
