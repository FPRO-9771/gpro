"""The machine, as the site knows it: a switch, the latest report, cut history.

The site never talks to a machine. The agent on the shop laptop posts a small
report every few seconds (``machine/report.py``), and tells the site when a cut
starts and ends. This service keeps what it was told:

- **The switch** (off, status only, on) says how much of this anyone can see.
- **The latest report is kept in memory,** not the database: the server is one
  instance with one worker (docs/deploy.md), so every visitor sees the same
  one, and a report costs no write. After a restart the status is unknown
  until the next report, at most half a minute.
- **Cut history** is one ``MachineRun`` row per job cut.
"""
from datetime import UTC, datetime
import threading
from typing import Dict, List, Optional, Tuple

from machine.contract import ProgramOutcome, State
from machine.report import StatusReport
from web.extensions import db
from web.models import Job, MachineRun, Part
from web.services.errors import InvalidError, NotFoundError
from web.services.settings_service import SettingsService

CONTROL_OFF, CONTROL_STATUS, CONTROL_ON = 'off', 'status', 'on'
CONTROL_LEVELS = (CONTROL_OFF, CONTROL_STATUS, CONTROL_ON)

# With no report for this long the machine's state is no longer known: the
# laptop is off or asleep, or the agent has stopped. An idle agent reports
# every 30 seconds
FRESH_SECONDS = 60.0

# How a run that ended is recorded: the contract's outcomes, less "running"
ENDINGS = tuple(outcome.value for outcome in ProgramOutcome
                if outcome is not ProgramOutcome.RUNNING)
RUN_CUTTING = 'cutting'            # no end yet, and the machine says it is on this job
RUN_NOT_REPORTED = 'not_reported'  # no end yet, and the machine is not on it: the end never arrived

_lock = threading.Lock()
_latest: Optional[Tuple[StatusReport, datetime]] = None  # the report, and when it arrived


def _now() -> datetime:
    return datetime.now(UTC)


def stored_time(moment: datetime) -> datetime:
    """As the database keeps times: UTC, with no zone."""
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC)
    return moment.replace(tzinfo=None)


def read_time(moment: Optional[datetime]) -> Optional[datetime]:
    """A time from the database, said to be UTC."""
    return moment.replace(tzinfo=UTC) if moment is not None else None


class MachineService:

    # --- The switch ---

    @staticmethod
    def control() -> str:
        """How much of machine control is switched on. Off until a mentor turns it."""
        return SettingsService.get_general_settings().machine_control or CONTROL_OFF

    @staticmethod
    def set_control(level: str) -> str:
        if level not in CONTROL_LEVELS:
            raise InvalidError(f"Machine control is one of: {', '.join(CONTROL_LEVELS)}")
        settings = SettingsService.get_general_settings()
        settings.machine_control = level
        db.session.commit()
        return level

    # --- Status ---

    @staticmethod
    def receive(report: StatusReport, now: Optional[datetime] = None) -> None:
        """Keep a report from the agent as the latest. Nothing is written to the database."""
        global _latest
        with _lock:
            _latest = (report, now or _now())

    @staticmethod
    def forget() -> None:
        """Know nothing, as after a restart."""
        global _latest
        with _lock:
            _latest = None

    @staticmethod
    def status(now: Optional[datetime] = None) -> Dict:
        """The latest report and how old it is. ``fresh`` is false when there is
        none, or none for a minute: its state is then only what was last seen."""
        with _lock:
            latest = _latest
        result = {'control': MachineService.control(), 'report': None,
                  'received_at': None, 'age_seconds': None, 'fresh': False}
        if latest is not None:
            report, received_at = latest
            age = max(0.0, ((now or _now()) - received_at).total_seconds())
            result.update(report=report, received_at=received_at, age_seconds=round(age, 1),
                          fresh=age < FRESH_SECONDS)
        return result

    @staticmethod
    def cutting_job_id(now: Optional[datetime] = None) -> Optional[str]:
        """The job the machine says it is cutting now, if it says so."""
        status = MachineService.status(now)
        report = status['report']
        if (status['fresh'] and report.job is not None and not report.is_check
                and report.state in (State.RUNNING, State.PAUSED)):
            return report.job.job_id
        return None

    # --- Cut history ---

    @staticmethod
    def start_run(run_id: str, part_id: str, job_id: str, part_name: str, job_name: str,
                  started_at: datetime, tool: Optional[str] = None,
                  agent_id: Optional[str] = None) -> MachineRun:
        """Record that a job has started to be cut. Told twice, it is recorded once."""
        run = db.session.get(MachineRun, run_id)
        if run is not None:
            return run
        run = MachineRun(
            id=run_id,
            # A part or job deleted since the cut was loaded leaves only its name
            part_id=part_id if db.session.get(Part, part_id) else None,
            job_id=job_id if db.session.get(Job, job_id) else None,
            part_name=part_name, job_name=job_name, tool=tool, agent_id=agent_id,
            started_at=stored_time(started_at),
        )
        db.session.add(run)
        db.session.commit()
        return run

    @staticmethod
    def finish_run(run_id: str, outcome: str, finished_at: datetime) -> MachineRun:
        """Record how a cut ended. Told twice, the first ending stands."""
        run = db.session.get(MachineRun, run_id)
        if run is None:
            raise NotFoundError('Cut')
        if outcome not in ENDINGS:
            raise InvalidError(f"A cut ends as one of: {', '.join(ENDINGS)}")
        if run.outcome is None:
            run.outcome = outcome
            run.finished_at = stored_time(finished_at)
            db.session.commit()
        return run

    @staticmethod
    def runs(part_id: Optional[str] = None, limit: int = 10) -> List[Dict]:
        """The most recent cuts, newest first; of one part, or of every part."""
        query = MachineRun.query
        if part_id is not None:
            query = query.filter_by(part_id=part_id)
        cutting = MachineService.cutting_job_id()
        return [MachineService.described(run, cutting)
                for run in query.order_by(MachineRun.started_at.desc()).limit(limit)]

    @staticmethod
    def described(run: MachineRun, cutting_job_id: Optional[str] = None) -> Dict:
        """A run with its state. One with no end is still cutting only if the
        machine says so; otherwise its end was never reported."""
        if run.outcome is not None:
            state = run.outcome
        elif run.job_id is not None and run.job_id == cutting_job_id:
            state = RUN_CUTTING
        else:
            state = RUN_NOT_REPORTED
        return {
            'run_id': run.id, 'part_id': run.part_id, 'job_id': run.job_id,
            'part_name': run.part_name, 'job_name': run.job_name, 'tool': run.tool,
            'started_at': read_time(run.started_at), 'finished_at': read_time(run.finished_at),
            'state': state,
        }
