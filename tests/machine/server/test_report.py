"""The status report, and sending it to the site."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading

import pytest

from machine.contract import (
    CONTRACT_VERSION, MachineKind, ProblemKind, ProgramOutcome, ProgramProgress, State,
    problem,
)
from machine.report import AgentIdentity, ReportJob, StatusReport, build_report
from machine.server.sender import (
    BUSY_SECONDS, IDLE_SECONDS, KEY_HEADER, REPORT_OP, ReportSender, http_post, may_report,
)
from tests.machine.helpers import LONG, make_status
from tests.machine.server.test_ops import as_input

NOW = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
AGENT = AgentIdentity(agent_id='abc', agent_name='Shop laptop', agent_version='dev',
                      contract_version=CONTRACT_VERSION, machine_kind=MachineKind.REAL)
JOB = ReportJob(part_id='part-7', job_id='job-12', part_name='Gusset', job_name='Holes', tool='1/8 end mill')


def running(line: int, total: int = 200, is_check: bool = False,
            outcome: ProgramOutcome = ProgramOutcome.RUNNING) -> ProgramProgress:
    return ProgramProgress(name='Holes', total_lines=total, line_reached=line,
                           is_check=is_check, started_at=NOW, outcome=outcome)


class TestBuildingAReport:

    def test_a_still_machine(self):
        report = build_report(make_status(), AGENT, NOW)
        assert report.agent == AGENT
        assert (report.state, report.problem, report.job) == (State.READY, None, None)
        assert report.percent_done is None and report.expected_finish is None
        assert report.sent_at == NOW

    def test_a_job_being_cut(self):
        status = make_status(state=State.RUNNING, program=running(50))
        report = build_report(status, AGENT, NOW, job=JOB, operation='Drill 4 holes',
                              seconds_remaining=600)
        assert report.job == JOB
        assert report.operation == 'Drill 4 holes'
        assert report.percent_done == 25.0
        assert report.seconds_remaining == 600
        assert report.expected_finish == NOW + timedelta(minutes=10)
        assert report.outcome == ProgramOutcome.RUNNING

    def test_a_check_is_said_to_be_one(self):
        report = build_report(make_status(state=State.RUNNING, program=running(10, is_check=True)),
                              AGENT, NOW)
        assert report.is_check

    def test_a_finished_program_has_no_progress_but_keeps_its_outcome(self):
        status = make_status(program=running(200, outcome=ProgramOutcome.FINISHED))
        report = build_report(status, AGENT, NOW, job=JOB, operation='Drill', seconds_remaining=5)
        assert report.outcome == ProgramOutcome.FINISHED
        assert report.job == JOB
        assert (report.percent_done, report.seconds_remaining, report.operation) == (None,) * 3

    def test_an_alarm_carries_its_sentence(self):
        status = make_status(state=State.ALARM, problem=problem(ProblemKind.ESTOP))
        report = build_report(status, AGENT, NOW)
        assert report.problem.sentence == 'The E-stop is pressed'

    def test_it_survives_the_trip_as_json(self):
        status = make_status(state=State.RUNNING, program=running(50))
        report = build_report(status, AGENT, NOW, job=JOB, seconds_remaining=60)
        assert StatusReport.model_validate(json.loads(report.model_dump_json())) == report

    def test_the_agent_reports_who_it_is(self, desk):
        report = desk.agent.report(NOW)
        assert report.agent.agent_id == desk.settings.agent_id
        assert report.agent.agent_name == 'Shop laptop'
        assert report.agent.contract_version == CONTRACT_VERSION
        assert report.agent.machine_kind == MachineKind.FAKE


class Outbox:
    """Where a test's reports go, with a clock in the test's hands."""

    def __init__(self, desk, site='http://localhost:5000'):
        desk.agent.settings = desk.settings.model_copy(update={'site': site})
        self.sent = []
        self.now = 0.0
        self.failing = False
        self.sender = ReportSender(desk.agent, post=self.post, clock=lambda: self.now)

    def post(self, report):
        if self.failing:
            raise OSError('no internet')
        self.sent.append(report)

    def after(self, seconds: float) -> bool:
        self.now += seconds
        return self.sender.step()


class TestWhenAReportIsSent:

    def test_the_first_look_sends_one(self, desk):
        outbox = Outbox(desk)
        assert outbox.after(0)
        assert outbox.sent[0].state == State.READY

    def test_an_idle_machine_reports_about_every_thirty_seconds(self, desk):
        outbox = Outbox(desk)
        outbox.after(0)
        assert not outbox.after(IDLE_SECONDS - 1)
        assert outbox.after(1)
        assert len(outbox.sent) == 2

    def test_a_running_program_reports_every_few_seconds(self, ready):
        outbox = Outbox(ready)
        ready.run('machine_run_program', as_input(LONG))
        outbox.after(0)
        assert not outbox.after(BUSY_SECONDS - 0.5)
        assert outbox.after(0.5)
        ready.run('machine_pause')
        outbox.after(0)
        assert outbox.after(BUSY_SECONDS)   # paused: the job is still on the machine

    def test_a_change_is_reported_at_once(self, ready):
        outbox = Outbox(ready)
        outbox.after(0)
        ready.run('machine_run_program', as_input(LONG))
        assert outbox.after(0.01)
        ready.fake.press('E-stop')
        assert outbox.after(0.01)
        assert [r.state for r in outbox.sent] == [State.READY, State.RUNNING, State.ALARM]
        assert outbox.sent[-1].problem.kind == ProblemKind.ESTOP
        assert not outbox.after(0.01)

    def test_a_position_changing_is_not_a_change(self, desk):
        outbox = Outbox(desk)
        desk.run('machine_jog', {'axis': 'x', 'distance': 5, 'speed': 20})
        outbox.after(0)
        desk.after(1.0)
        assert not outbox.after(1.0)

    def test_a_report_that_cannot_be_sent_is_dropped_and_the_next_goes(self, desk):
        outbox = Outbox(desk)
        outbox.failing = True
        assert outbox.after(0)                  # tried
        assert not outbox.after(1)              # not hammered
        outbox.failing = False
        assert outbox.after(IDLE_SECONDS)
        assert len(outbox.sent) == 1

    def test_with_no_machine_key_nothing_is_sent(self, desk):
        desk.agent.settings = desk.settings.model_copy(update={'machine_key': None})
        sender = ReportSender(desk.agent)
        assert not sender.enabled
        assert not sender.step()

    def test_a_pretend_machine_never_reports_to_the_live_site(self, desk):
        outbox = Outbox(desk, site='https://cnc.fpro.team')
        assert not outbox.sender.enabled
        assert not outbox.after(0)
        assert outbox.sent == []

    @pytest.mark.parametrize('kind, site, allowed', [
        (MachineKind.REAL, 'https://cnc.fpro.team', True),
        (MachineKind.REAL, 'http://localhost:5000', True),
        (MachineKind.FAKE, 'http://localhost:5000', True),
        (MachineKind.SIMULATED, 'http://127.0.0.1:5000', True),
        (MachineKind.FAKE, 'https://cnc.fpro.team', False),
        (MachineKind.SIMULATED, 'https://cnc.fpro.team', False),
        (MachineKind.FAKE, 'https://localhost.evil.example', False),
    ])
    def test_who_may_report_where(self, kind, site, allowed):
        assert may_report(kind, site) is allowed

    def test_the_sender_runs_by_itself_and_wakes_on_a_change(self, ready):
        ready.agent.settings = ready.settings.model_copy(update={'site': 'http://localhost:1'})
        sent, heard = [], threading.Event()

        def post(report):
            sent.append(report)
            if report.state == State.ALARM:
                heard.set()

        sender = ReportSender(ready.agent, post=post).start()
        try:
            ready.fake.press('E-stop')
            assert heard.wait(3.0)
        finally:
            sender.close()


class TestPostingToTheSite:

    def test_a_report_reaches_a_site_with_the_machine_key(self, desk):
        received = []

        class Site(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                received.append((self.path, self.headers[KEY_HEADER],
                                 self.headers['Content-Type'], json.loads(body)))
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(('127.0.0.1', 0), Site)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05},
                         daemon=True).start()
        try:
            report = desk.agent.report(NOW)
            http_post(f'http://127.0.0.1:{server.server_address[1]}/', 'the-key')(report)
        finally:
            server.shutdown()
            server.server_close()
        path, key, content_type, body = received[0]
        assert path == f'/api/ops/{REPORT_OP}'
        assert key == 'the-key'
        assert content_type == 'application/json'
        assert StatusReport.model_validate(body) == report
        assert 'the-key' not in json.dumps(body)

    def test_a_site_that_is_not_there_is_an_error_the_sender_takes(self, desk):
        with pytest.raises(OSError):
            http_post('http://127.0.0.1:1', 'k')(desk.agent.report(NOW))
