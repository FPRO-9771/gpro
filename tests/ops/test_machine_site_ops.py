"""The machine on the site: the switch, status reports, cut history, and who may
run which. No machine of any kind is involved: only made-up reports."""
from datetime import UTC, datetime, timedelta

import pytest

from machine.contract import Activity, MachineKind, ProgramOutcome, State
from machine.report import AgentIdentity, ReportJob, StatusReport
from web.models import MachineRun
from web.ops import (
    SOURCE_MACHINE_KEY, SOURCE_MCP, SOURCE_WEB, OpContext, OpDenied, OpInvalid, OpNotFound,
    all_ops, is_allowed, run_op, tool_definitions,
)
from web.ops.machine_key_ops import MACHINE_KEY_OPS
from web.ops.mcp_allowlist import MCP_ALLOWED_OPS
from web.services.machine_service import FRESH_SECONDS, MachineService

WEB = OpContext(source=SOURCE_WEB)
MENTOR = OpContext(source=SOURCE_WEB, mentor=True)
AGENT = OpContext(source=SOURCE_MACHINE_KEY)
NOW = datetime(2026, 12, 15, 14, 10, tzinfo=UTC)
IDENTITY = AgentIdentity(agent_id='a1b2', agent_name='Shop laptop', agent_version='abc123',
                         contract_version='1', machine_kind=MachineKind.REAL)


def report(state=State.READY, activity=Activity.NONE, **fields) -> dict:
    """A made-up report, as the agent would post it."""
    return StatusReport(agent=IDENTITY, state=state, activity=activity, sent_at=NOW,
                        **fields).model_dump(mode='json')


def cutting(job_id, **fields) -> dict:
    job = ReportJob(part_id='p', job_id=job_id, part_name='Gusset', job_name='Holes')
    return report(State.RUNNING, Activity.RUNNING, job=job, outcome=ProgramOutcome.RUNNING,
                  percent_done=42.0, **fields)


def start(job, run_id='run-0001', **fields):
    return run_op('start_machine_run', {
        'run_id': run_id, 'part_id': job.part_id, 'job_id': job.id, 'part_name': 'Test Part',
        'job_name': job.name, 'tool': '1/8 drill', 'agent_id': 'a1b2',
        'started_at': NOW.isoformat(), **fields}, AGENT)


def finish(run_id='run-0001', outcome='finished', minutes=12):
    return run_op('finish_machine_run', {
        'run_id': run_id, 'outcome': outcome,
        'finished_at': (NOW + timedelta(minutes=minutes)).isoformat()}, AGENT)


class TestWhoMayRunWhat:

    def test_the_machine_key_opens_exactly_these(self):
        assert MACHINE_KEY_OPS == {
            'report_machine_status', 'start_machine_run', 'finish_machine_run',
            'record_work_zero'}
        assert {o.name for o in all_ops() if is_allowed(o.name, SOURCE_MACHINE_KEY)} \
            == MACHINE_KEY_OPS

    def test_every_name_on_the_list_is_a_real_op(self):
        assert MACHINE_KEY_OPS <= {o.name for o in all_ops()}

    def test_the_key_opens_nothing_else(self, app, sample_part):
        for name in ('get_part', 'list_parts', 'get_machine_status', 'list_machine_runs',
                     'set_machine_control', 'update_general_settings', 'delete_part'):
            with pytest.raises(OpDenied):
                run_op(name, {'part_id': sample_part.id}, AGENT)
        assert tool_definitions(SOURCE_MACHINE_KEY) and all(
            tool['name'] in MACHINE_KEY_OPS for tool in tool_definitions(SOURCE_MACHINE_KEY))

    def test_nobody_signed_in_can_report_for_the_machine(self, app):
        for name in MACHINE_KEY_OPS:
            with pytest.raises(OpDenied):
                run_op(name, {}, MENTOR)

    def test_ai_can_do_none_of_it(self, app):
        machine_ops = {'report_machine_status', 'get_machine_status', 'set_machine_control',
                       'start_machine_run', 'finish_machine_run', 'list_machine_runs'}
        assert not machine_ops & set(MCP_ALLOWED_OPS)
        for name in machine_ops:
            assert not is_allowed(name, SOURCE_MCP)


class TestTheSwitch:

    def test_off_until_someone_turns_it(self, app):
        assert MachineService.control() == 'off'
        assert run_op('get_machine_status', {}, WEB).control == 'off'

    def test_a_mentor_turns_it(self, app):
        assert run_op('set_machine_control', {'control': 'status'}, MENTOR).control == 'status'
        assert run_op('get_machine_status', {}, WEB).control == 'status'

    def test_only_a_mentor(self, app):
        with pytest.raises(OpDenied, match='mentor'):
            run_op('set_machine_control', {'control': 'on'}, WEB)
        assert MachineService.control() == 'off'

    def test_one_of_three(self, app):
        with pytest.raises(OpInvalid):
            run_op('set_machine_control', {'control': 'maybe'}, MENTOR)

    def test_the_general_settings_op_cannot_turn_it(self, app):
        with pytest.raises(OpInvalid):
            run_op('update_general_settings', {'machine_control': 'on'}, WEB)

    def test_reports_are_received_while_it_is_off(self, app):
        run_op('report_machine_status', report(), AGENT)
        assert run_op('get_machine_status', {}, WEB).report.state == State.READY


class TestStatus:

    def test_never_a_report(self, app):
        status = run_op('get_machine_status', {}, WEB)
        assert status.report is None and status.received_at is None
        assert status.age_seconds is None and status.fresh is False

    def test_the_latest_report_comes_back_whole(self, app):
        run_op('report_machine_status', report(), AGENT)
        assert run_op('report_machine_status', cutting('j1', seconds_remaining=720.0),
                      AGENT).received
        status = run_op('get_machine_status', {}, WEB)
        assert status.fresh and status.age_seconds < 5
        assert status.report.state == State.RUNNING
        assert status.report.job.job_name == 'Holes'
        assert status.report.percent_done == 42.0
        assert status.report.agent.agent_name == 'Shop laptop'

    def test_a_report_is_not_written_to_the_database(self, app):
        from sqlalchemy import event
        from web.extensions import db
        writes = []
        event.listen(db.engine, 'before_cursor_execute',
                     lambda conn, cursor, statement, *rest: writes.append(statement)
                     if not statement.lstrip().upper().startswith('SELECT') else None)
        run_op('report_machine_status', report(), AGENT)
        assert writes == []

    def test_no_report_for_a_minute_is_not_fresh_but_is_still_shown(self, app):
        MachineService.receive(StatusReport.model_validate(report()), now=NOW)
        soon = MachineService.status(now=NOW + timedelta(seconds=FRESH_SECONDS - 1))
        late = MachineService.status(now=NOW + timedelta(seconds=FRESH_SECONDS + 1))
        assert soon['fresh'] is True
        assert late['fresh'] is False and late['report'].state == State.READY
        assert late['received_at'] == NOW and late['age_seconds'] == FRESH_SECONDS + 1

    def test_a_report_with_a_field_the_site_does_not_know_is_refused(self, app):
        with pytest.raises(OpInvalid):
            run_op('report_machine_status', {**report(), 'position': {'x': 1}}, AGENT)

    def test_a_report_must_be_a_whole_one(self, app):
        with pytest.raises(OpInvalid):
            run_op('report_machine_status', {'state': 'ready'}, AGENT)
        assert run_op('get_machine_status', {}, WEB).report is None


class TestCutHistory:

    def test_a_cut_from_start_to_end(self, app, sample_job):
        started = start(sample_job)
        assert started.run_id == 'run-0001' and started.finished_at is None
        ended = finish(outcome='finished')
        assert ended.state == 'finished'
        assert ended.finished_at - ended.started_at == timedelta(minutes=12)
        assert ended.started_at == NOW
        runs = run_op('list_machine_runs', {}, WEB).runs
        assert [(r.part_name, r.job_name, r.tool, r.state) for r in runs] == [
            ('Test Part', 'Drill', '1/8 drill', 'finished')]

    @pytest.mark.parametrize('outcome', ['finished', 'stopped', 'failed'])
    def test_the_outcome_is_the_contracts(self, app, sample_job, outcome):
        start(sample_job)
        assert finish(outcome=outcome).state == outcome

    def test_running_is_not_an_ending(self, app, sample_job):
        start(sample_job)
        with pytest.raises(OpInvalid):
            finish(outcome='running')

    def test_a_start_received_twice_is_one_cut(self, app, sample_job):
        start(sample_job)
        start(sample_job, part_name='Sent again')
        assert MachineRun.query.count() == 1
        assert run_op('list_machine_runs', {}, WEB).runs[0].part_name == 'Test Part'

    def test_an_end_received_twice_keeps_the_first(self, app, sample_job):
        start(sample_job)
        finish(outcome='stopped', minutes=3)
        again = finish(outcome='finished', minutes=30)
        assert again.state == 'stopped'
        assert again.finished_at == NOW + timedelta(minutes=3)

    def test_an_end_can_arrive_long_after(self, app, sample_job):
        start(sample_job)
        assert finish(minutes=60 * 24 * 3).state == 'finished'

    def test_an_end_for_a_cut_never_started(self, app):
        with pytest.raises(OpNotFound, match='Cut'):
            finish(run_id='run-nope')

    def test_no_end_and_the_machine_is_on_it_is_cutting(self, app, sample_job):
        start(sample_job)
        run_op('report_machine_status', cutting(sample_job.id), AGENT)
        assert run_op('list_machine_runs', {}, WEB).runs[0].state == 'cutting'

    def test_no_end_and_the_machine_is_not_on_it_was_not_reported(self, app, sample_job):
        """Whether the machine is cutting comes from its status, never from this table."""
        start(sample_job)
        assert run_op('list_machine_runs', {}, WEB).runs[0].state == 'not_reported'
        run_op('report_machine_status', report(), AGENT)
        assert run_op('list_machine_runs', {}, WEB).runs[0].state == 'not_reported'
        run_op('report_machine_status', cutting('some-other-job'), AGENT)
        assert run_op('list_machine_runs', {}, WEB).runs[0].state == 'not_reported'

    def test_a_check_is_not_a_cut(self, app, sample_job):
        start(sample_job)
        run_op('report_machine_status', cutting(sample_job.id, is_check=True), AGENT)
        assert run_op('list_machine_runs', {}, WEB).runs[0].state == 'not_reported'

    def test_newest_first_and_by_part(self, app, sample_job, sample_cut_job):
        start(sample_job, run_id='run-0001')
        start(sample_cut_job, run_id='run-0002',
              started_at=(NOW + timedelta(hours=1)).isoformat())
        start(sample_job, run_id='run-0003',
              started_at=(NOW + timedelta(hours=2)).isoformat())
        ids = lambda **data: [r.run_id for r in run_op('list_machine_runs', data, WEB).runs]
        assert ids() == ['run-0003', 'run-0002', 'run-0001']
        assert ids(part_id=sample_job.part_id) == ['run-0003', 'run-0001']
        assert ids(part_id=sample_job.part_id, limit=1) == ['run-0003']

    def test_a_cut_of_a_part_deleted_since_keeps_its_names(self, app):
        class Gone:
            id, part_id, name = 'no-such-job', 'no-such-part', 'Holes'
        run = start(Gone)
        assert run.part_id is None and run.job_id is None
        assert (run.part_name, run.job_name) == ('Test Part', 'Holes')

    def test_history_outlives_the_part(self, app, sample_job):
        start(sample_job)
        finish()
        run_op('delete_part', {'part_id': sample_job.part_id}, WEB)
        runs = run_op('list_machine_runs', {}, WEB).runs
        assert [(r.part_name, r.state) for r in runs] == [('Test Part', 'finished')]


class TestTheAgentAndTheSiteAgree:

    def test_what_the_agent_sends_is_what_the_site_takes(self, app):
        """The real agent's report, on the fake machine, through the site's op; and the
        same report is what the agent gives a page on the laptop."""
        from machine.fake import FakeMachine, ManualClock
        from machine.server.agent import Agent
        from machine.server.ops import SOURCE_PAGE
        from machine.server.settings import new_settings

        fake = FakeMachine(clock=ManualClock())
        try:
            agent = Agent(fake, new_settings(name='Bench'))
            sent = agent.report().model_dump(mode='json')
            assert run_op('report_machine_status', sent, AGENT).received
            shown = run_op('get_machine_status', {}, WEB).report
            assert shown.agent.agent_name == 'Bench' and shown.state == agent.report().state

            for_a_page = agent.registry.run_op(
                'get_status_report', {}, OpContext(source=SOURCE_PAGE, actor='tab'))
            assert for_a_page.model_dump(mode='json', exclude={'sent_at'}) \
                == shown.model_dump(mode='json', exclude={'sent_at'})
        finally:
            fake.close()
