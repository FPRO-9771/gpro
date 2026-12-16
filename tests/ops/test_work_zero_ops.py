"""The record of work zero on the site, and saved places."""
from datetime import UTC, datetime, timedelta

import pytest

from machine.fake import FakeMachine, ManualClock
from machine.rig import Situation
from machine.server.agent import Agent
from machine.server.settings import new_settings
from web.extensions import db
from web.models import Part, WorkZero
from web.ops import (
    SOURCE_MACHINE_KEY, SOURCE_MCP, SOURCE_WEB, OpConflict, OpContext, OpDenied, OpInvalid,
    OpNotFound, is_allowed, run_op,
)

WEB = OpContext(source=SOURCE_WEB)
MENTOR = OpContext(source=SOURCE_WEB, mentor=True)
AGENT = OpContext(source=SOURCE_MACHINE_KEY)
NOW = datetime(2026, 12, 16, 15, 42, tzinfo=UTC)


def record(zero_id='zero-0001', hours=0, **fields):
    return run_op('record_work_zero', {
        'id': zero_id, 'agent_id': 'a1b2', 'set_at': (NOW + timedelta(hours=hours)).isoformat(),
        'x': 4.0, 'y': 5.0, 'xy_from': 'Tube fence, left', **fields}, AGENT)


def part_zero(part_id):
    return run_op('get_part_zero', {'part_id': part_id}, WEB).zero


class TestTheRecord:

    def test_a_part_with_none(self, app, sample_part):
        assert part_zero(sample_part.id) is None

    def test_the_parts_zero_says_where_when_how_and_for_which_job(self, app, sample_job):
        record(part_id=sample_job.part_id, job_id=sample_job.id)
        zero = part_zero(sample_job.part_id)
        assert (zero.x, zero.y, zero.z) == (4.0, 5.0, None)
        assert (zero.set_at, zero.xy_from, zero.job_name) == (NOW, 'Tube fence, left', 'Drill')

    def test_it_is_the_newest_by_when_it_was_set_not_when_it_arrived(self, app, sample_part):
        record('zero-0002', hours=2, x=9.0, part_id=sample_part.id)
        record('zero-0001', hours=1, x=1.0, part_id=sample_part.id)
        assert part_zero(sample_part.id).x == 9.0

    def test_one_with_no_job_loaded_is_no_parts(self, app, sample_part):
        record()
        assert WorkZero.query.count() == 1 and part_zero(sample_part.id) is None

    def test_received_twice_is_kept_once_as_it_first_was(self, app, sample_part):
        record(part_id=sample_part.id)
        record(part_id=sample_part.id, x=7.0)
        assert WorkZero.query.count() == 1 and part_zero(sample_part.id).x == 4.0

    def test_setting_zero_is_not_an_edit_of_the_part(self, app, sample_part):
        version, modified = sample_part.version, sample_part.modified_at
        record(part_id=sample_part.id)
        part = db.session.get(Part, sample_part.id)
        assert (part.version, part.modified_at) == (version, modified)

    def test_for_a_part_deleted_since(self, app):
        assert record(part_id='gone', job_id='gone').recorded
        assert WorkZero.query.one().part_id is None

    def test_a_part_there_is_not(self, app):
        with pytest.raises(OpNotFound):
            part_zero('no-such-part')

    def test_what_the_agent_sends_is_what_the_site_takes(self, app):
        fake = FakeMachine(situation=Situation(homed=True), clock=ManualClock())
        agent = Agent(fake, new_settings(site='http://localhost:5000'))
        fake.set_work_zero(['x', 'y', 'z'])
        agent.zeros.was_set(['x', 'y', 'z'], fake.status(), 'by eye')
        sent, = agent.outbox.waiting('http://localhost:5000')
        assert run_op(sent['op'], sent['data'], AGENT).recorded
        report = agent.report().model_dump(mode='json')
        assert run_op('report_machine_status', report, AGENT).received
        shown = run_op('get_machine_status', {}, WEB).report
        assert shown.last_zero == agent.zeros.latest and set(shown.work_zero) == set('xyz')


def save(name='Tube fence, left', kind='zero', x=4.0, y=5.0, ctx=MENTOR, **fields):
    return run_op('save_machine_place', {'name': name, 'kind': kind, 'x': x, 'y': y, **fields}, ctx)


def places():
    return run_op('list_machine_places', {}, WEB).places


class TestPlaces:

    def test_any_number_of_zeros_by_name(self, app, mentor):
        save('Tube fence, left', ctx=OpContext(source=SOURCE_WEB, mentor=True, user_id=mentor.id))
        save('Sheet corner', x=0.5)
        assert [(p.name, p.x) for p in places()] == [('Sheet corner', 0.5), ('Tube fence, left', 4.0)]
        assert places()[1].saved_by == 'Test Mentor'

    @pytest.mark.parametrize('kind', ['tool_change', 'check'])
    def test_one_of_each_other_kind_which_moves(self, app, kind):
        first = save('Front', kind=kind)
        second = save('Front, nearer', kind=kind, x=8.0)
        assert second.place_id == first.place_id
        assert [(p.name, p.x) for p in places()] == [('Front, nearer', 8.0)]

    def test_a_place_can_be_measured_again(self, app):
        place = save()
        save(x=4.01, place_id=place.place_id)
        assert [p.x for p in places()] == [4.01]
        with pytest.raises(OpInvalid):
            save(kind='check', place_id=place.place_id)

    def test_two_cannot_share_a_name(self, app):
        save()
        other = save('Sheet corner')
        with pytest.raises(OpConflict, match='already a place'):
            save('tube fence, LEFT ')
        with pytest.raises(OpConflict):
            run_op('rename_machine_place',
                   {'place_id': other.place_id, 'name': 'Tube fence, left'}, MENTOR)
        with pytest.raises(OpInvalid):
            save('   ')
        assert len(places()) == 2

    def test_rename_and_delete(self, app):
        place = save()
        renamed = run_op('rename_machine_place',
                         {'place_id': place.place_id, 'name': 'Left fence'}, MENTOR)
        assert (renamed.name, renamed.x) == ('Left fence', 4.0)
        assert run_op('delete_machine_place', {'place_id': place.place_id}, MENTOR).deleted
        assert places() == []
        with pytest.raises(OpNotFound, match='Place'):
            run_op('delete_machine_place', {'place_id': place.place_id}, MENTOR)


class TestWhoMay:

    def test_changing_places_is_for_mentors(self, app):
        with pytest.raises(OpDenied, match='mentor'):
            save(ctx=WEB)
        for name, data in (('rename_machine_place', {'place_id': 1, 'name': 'x'}),
                           ('delete_machine_place', {'place_id': 1})):
            with pytest.raises(OpDenied):
                run_op(name, data, WEB)

    def test_only_the_agent_records_a_zero(self, app):
        with pytest.raises(OpDenied):
            run_op('record_work_zero', {}, MENTOR)

    def test_none_of_it_is_for_ai(self, app):
        for name in ('record_work_zero', 'get_part_zero', 'list_machine_places',
                     'save_machine_place', 'rename_machine_place', 'delete_machine_place'):
            assert not is_allowed(name, SOURCE_MCP)
