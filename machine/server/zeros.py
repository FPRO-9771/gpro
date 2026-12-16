"""The record of work zero: every way of setting it ends here.

However zero is set (where the tool is, at a machine position, with the probe),
what is written down is read back from the machine afterwards: where zero now
is, for each axis that has one. So a record is what the machine has, not what
it was asked for, and an axis that was not touched is carried along in it.

The newest is kept on this laptop, to be offered again after the position is
lost; each one goes to the site through the outbox.

Nothing is recorded while the machine does not know where it is: a position on
a machine that was not homed means nothing the next time it is switched on.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path
import threading
from typing import Callable, Iterable, Optional
import uuid

from pydantic import ValidationError

from machine.contract import MachineStatus, State
from machine.report import BY_PROBE, ReportJob, WorkZero, zeros_set
from machine.server.outbox import read_json, write_json

log = logging.getLogger(__name__)

FILE_NAME = 'work_zero.json'
SAME = 0.0005       # inches: two zeros nearer than this are one


@dataclass
class _Probing:
    """A probe on its way: what there was before it."""
    z: Optional[float]
    moved: bool = False     # has it been seen moving yet
    stopped: bool = False   # was Stop pressed


class ZeroRecorder:

    def __init__(self, agent_id: str, send: Callable[[WorkZero], None],
                 job: Callable[[], Optional[ReportJob]], folder: Optional[Path] = None):
        self._agent_id = agent_id
        self._send = send
        self._job = job
        self._path = folder / FILE_NAME if folder else None
        self._lock = threading.Lock()
        self._probing: Optional[_Probing] = None
        self.latest: Optional[WorkZero] = self._kept()

    def _kept(self) -> Optional[WorkZero]:
        kept = read_json(self._path, None)
        try:
            return WorkZero.model_validate(kept) if kept else None
        except ValidationError as problem:
            log.error('%s is not a zero record, and is left aside: %s', self._path, problem)
            return None

    # --- Zero set at once ---

    def was_set(self, axes: Iterable[str], status: MachineStatus, came_from: str) -> None:
        """Zero was just set on these axes. ``status`` is the machine's since."""
        if status.problem is None:      # a machine that refused it says so there
            self._record({axis.lower() for axis in axes}, status, came_from)

    # --- Zero set by a probe, which takes a while ---

    def probe_starting(self, status: MachineStatus) -> None:
        with self._lock:
            self._probing = _Probing(z=zeros_set(status).get('z'))

    def probe_refused(self) -> None:
        with self._lock:
            self._probing = None

    def stop_pressed(self) -> None:
        with self._lock:
            if self._probing is not None:
                self._probing.stopped = True

    def hear(self, status: MachineStatus) -> None:
        """Called with each status. When a probe has ended, records it if it set Z."""
        with self._lock:
            probing = self._probing
            if probing is None:
                return
            if status.state in (State.MOVING, State.PAUSED):
                probing.moved = True
                return
            if not probing.moved:
                return              # it has not begun: this is from before it
            self._probing = None
        z = zeros_set(status).get('z')
        if z is None:
            return
        changed = probing.z is None or abs(z - probing.z) > SAME
        # The same Z again is a probe that worked, unless it was cut short
        if changed or not (probing.stopped or status.problem):
            self._record({'z'}, status, BY_PROBE)

    # --- The record ---

    def _record(self, axes: set, status: MachineStatus, came_from: str) -> None:
        zero = zeros_set(status)
        if not axes & set('xyz') or not zero:
            return
        with self._lock:
            before, job = self.latest, self._job()
            xy_from = z_from = z_tool = None
            if 'x' in zero or 'y' in zero:
                xy_from = came_from if axes & {'x', 'y'} else before and before.xy_from
            if 'z' in zero:
                if 'z' in axes:
                    z_from, z_tool = came_from, job.tool if job else None
                elif before:
                    z_from, z_tool = before.z_from, before.z_tool
            record = WorkZero(
                id=str(uuid.uuid4()), agent_id=self._agent_id,
                set_at=datetime.now(timezone.utc),
                x=zero.get('x'), y=zero.get('y'), z=zero.get('z'),
                xy_from=xy_from, z_from=z_from, z_tool=z_tool,
                part_id=job.part_id if job else None, job_id=job.job_id if job else None)
            self.latest = record
            write_json(self._path, record.model_dump(mode='json'))
        self._send(record)
