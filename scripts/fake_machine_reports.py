"""Post made-up machine reports to a copy of the site, to build its pages with
no agent and no machine.

    python scripts/fake_machine_reports.py --key dev-key                # a tour of every state
    python scripts/fake_machine_reports.py --key dev-key --scene cutting
    python scripts/fake_machine_reports.py --key dev-key --scene alarm --once

The site must have the same key (``MACHINE_KEY=dev-key flask run``), and machine
control switched to "status only" or "on" (Settings, General) for anything to
show. ``--part`` and ``--job`` (ids from a part's address) make the cut one of
a real job, and record it in cut history.
"""
import argparse
from datetime import UTC, datetime
import json
import time
from urllib import error, request
import uuid

from machine.contract import Activity, MachineKind, Problem, ProblemKind, ProgramOutcome, State
from machine.report import KEY_HEADER, REPORT_OP, AgentIdentity, ReportJob, StatusReport

AGENT = AgentIdentity(agent_id='made-up-reports', agent_name='Made-up reports',
                      agent_version='dev', contract_version='1', machine_kind=MachineKind.FAKE)
CUT_SECONDS = 60.0   # how long the made-up cut lasts
SCENES = ('tour', 'ready', 'moving', 'cutting', 'checking', 'paused', 'alarm', 'disconnected')


def report(state, activity=Activity.NONE, **fields) -> StatusReport:
    return StatusReport(agent=AGENT, state=state, activity=activity,
                        sent_at=datetime.now(UTC), **fields)


def cutting(job, done: float, state=State.RUNNING, is_check=False) -> StatusReport:
    """Part-way through a program: ``done`` from 0 to 1."""
    left = CUT_SECONDS * (1 - done)
    return report(
        state, Activity.CHECKING if is_check else Activity.RUNNING, job=job,
        operation='Circle 2 of 5', program_name=job.job_name if job else 'bracket.nc',
        is_check=is_check, outcome=ProgramOutcome.RUNNING, percent_done=round(100 * done, 1),
        seconds_remaining=left,
        expected_finish=datetime.fromtimestamp(time.time() + left, UTC))


def scene(name: str, job, done: float = 0.42) -> StatusReport:
    if name == 'ready':
        return report(State.READY)
    if name == 'moving':
        return report(State.MOVING, Activity.JOGGING)
    if name == 'cutting':
        return cutting(job, done)
    if name == 'checking':
        return cutting(job, done, is_check=True)
    if name == 'paused':
        return cutting(job, done, state=State.PAUSED)
    if name == 'alarm':
        return report(State.ALARM, problem=Problem(
            kind=ProblemKind.LIMIT,
            sentence='A limit switch was hit. The machine no longer knows exactly where it is.'))
    if name == 'disconnected':
        return report(State.DISCONNECTED, problem=Problem(
            kind=ProblemKind.LINK_LOST,
            sentence='The control box is off, or its USB cable is unplugged.'))
    raise ValueError(name)


class Site:

    def __init__(self, address: str, key: str):
        self.address, self.key = address.rstrip('/'), key

    def call(self, op: str, data: dict) -> None:
        call = request.Request(
            f'{self.address}/api/ops/{op}', data=json.dumps(data).encode(), method='POST',
            headers={'Content-Type': 'application/json', KEY_HEADER: self.key})
        try:
            with request.urlopen(call, timeout=5) as response:
                response.read()
        except error.HTTPError as problem:
            print(f'  the site refused {op}: {problem.code} {problem.read().decode()[:200]}')
        except OSError as problem:
            print(f'  could not reach the site: {problem}')

    def send(self, status: StatusReport) -> None:
        print(f'{status.sent_at:%H:%M:%S}  {status.state.value:<13}'
              f'{"" if status.percent_done is None else f"{status.percent_done:5.1f}%"}')
        self.call(REPORT_OP, status.model_dump(mode='json'))


def tour(site: Site, job, every: float) -> None:
    """Ready, a jog, a check, a whole cut with a pause in it, done; then an
    alarm and the control box off. Round and round."""
    def hold(name, seconds, done=0.42):
        until = time.time() + seconds
        while time.time() < until:
            site.send(scene(name, job, done))
            time.sleep(every)

    while True:
        hold('ready', 8)
        hold('moving', 5)
        hold('checking', 5, done=0.6)
        run_id = str(uuid.uuid4())
        if job is not None:
            site.call('start_machine_run', {
                'run_id': run_id, 'part_id': job.part_id, 'job_id': job.job_id,
                'part_name': job.part_name, 'job_name': job.job_name, 'tool': job.tool,
                'agent_id': AGENT.agent_id, 'started_at': datetime.now(UTC).isoformat()})
        started = time.time()
        paused = False
        while (done := (time.time() - started) / CUT_SECONDS) < 1:
            if not paused and done > 0.5:
                hold('paused', 8, done)
                started += 8
                paused = True
            site.send(cutting(job, done))
            time.sleep(every)
        if job is not None:
            site.call('finish_machine_run', {
                'run_id': run_id, 'outcome': 'finished',
                'finished_at': datetime.now(UTC).isoformat()})
        site.send(report(State.READY, job=job, program_name=job.job_name if job else 'bracket.nc',
                         outcome=ProgramOutcome.FINISHED))
        hold('ready', 8)
        hold('alarm', 8)
        hold('disconnected', 8)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--site', default='http://localhost:5000')
    parser.add_argument('--key', required=True, help="the site's MACHINE_KEY")
    parser.add_argument('--scene', choices=SCENES, default='tour')
    parser.add_argument('--once', action='store_true', help='send one report and stop')
    parser.add_argument('--every', type=float, default=2.5, help='seconds between reports')
    parser.add_argument('--part', help='a part id, to cut a real job')
    parser.add_argument('--job', help='a job id of that part')
    parser.add_argument('--part-name', default='Gusset plate')
    parser.add_argument('--job-name', default='Holes')
    args = parser.parse_args()

    site = Site(args.site, args.key)
    job = ReportJob(part_id=args.part or 'no-such-part', job_id=args.job or 'no-such-job',
                    part_name=args.part_name, job_name=args.job_name, tool='1/8" end mill')
    try:
        if args.scene == 'tour' and not args.once:
            tour(site, job, args.every)
        while True:
            site.send(scene('ready' if args.scene == 'tour' else args.scene, job))
            if args.once:
                return
            time.sleep(args.every)
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
