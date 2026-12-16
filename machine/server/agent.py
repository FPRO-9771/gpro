"""The agent: one machine, who this agent is, and who is driving.

Everything the local API offers hangs off this object. It is given its machine
when it is made and never learns what is behind it.

**The machine does nothing this agent did not ask for.** Two moments would
otherwise leave it working with nobody behind it, and at both the agent stops
it (the contract's ``stop``: brought to rest, spindle off):

- *the agent is ending* (a logout, a shutdown): ``bring_to_rest``;
- *the machine is found busy* when the agent starts, or when a lost connection
  comes back: an agent that died in the middle of a cut and was started again,
  or a link that dropped. Whatever was running cannot be carried on from here,
  and the board would otherwise finish the moves it holds and sit in the stock
  with the spindle turning.

What neither covers is the time with no agent at all. That is the E-stop's.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
from typing import Callable, Optional

import logging

from machine.contract import (
    CONTRACT_VERSION, Machine, MachineError, MachineStatus, State,
)
from machine.report import (
    WORK_ZERO_OP, AgentIdentity, ReportJob, StatusReport, WorkZero, build_report,
)
from machine.server import AGENT_VERSION, DEV_VERSION
from machine.server.diagnostics import RecentLog
from machine.server.drive import Control, JogHold
from machine.server.events import Hub
from machine.server.ops import AgentInfo, Diagnostics, build_registry
from machine.server.outbox import Outbox, may_report
from machine.server.settings import AgentSettings
from machine.server.zeros import ZeroRecorder

log = logging.getLogger(__name__)

# In one of these, or with its spindle on, the machine is doing something.
BUSY = (State.MOVING, State.RUNNING, State.PAUSED)
ENDING = 'The agent is ending'
FOUND_BUSY = 'The machine was found busy with nothing this agent asked for'


def doing_something(status: MachineStatus) -> bool:
    return status.state in BUSY or status.spindle.on

# The kinds of event a stream carries
STATUS_EVENT = 'status'   # the machine's status: a MachineStatus
AGENT_EVENT = 'agent'     # who this agent is and who is driving: an AgentInfo


class Agent:

    def __init__(self, machine: Machine, settings: AgentSettings,
                 version: str = AGENT_VERSION, folder: Optional[Path] = None):
        """``folder`` is where it keeps what must outlive it: the last zero, and
        what the site has not been told. Without one, they are in memory only."""
        self.machine = machine
        self.settings = settings
        self.version = version
        self.hub = Hub()
        self.control = Control(changed=self._tell_agent)
        self.hold = JogHold(machine)
        # The job being cut, when a cut was started from a job (unit 08 sets it)
        self.job: Optional[ReportJob] = None
        self.outbox = Outbox(folder)
        self.zeros = ZeroRecorder(settings.agent_id, send=self._tell_site_of_zero,
                                  job=lambda: self.job, folder=folder)
        # The version of the agent the site has, once it has been asked (updates.py)
        self.latest_version: Optional[str] = None
        # What was logged lately; whoever starts the agent attaches it to the logging
        self.recent_log = RecentLog()
        self.registry = build_registry(self)
        # True until the machine has been seen connected, and again whenever the
        # connection is lost: what it is found doing then is not this agent's
        self._unseen = True
        self._seeing = threading.Lock()
        self._rescue: Optional[threading.Thread] = None
        self._unsubscribe: Optional[Callable[[], None]] = None

    def start(self) -> 'Agent':
        """Begin following the machine."""
        if self._unsubscribe is None:
            self._unsubscribe = self.machine.subscribe(self._tell_status)
            self._tell_status(self.machine.status())
            self._tell_agent()
            self.hold.start()
        return self

    def bring_to_rest(self) -> bool:
        """The agent is ending: stop whatever the machine is doing, spindle off.

        A stop is a ruined part at worst; a machine left working with nothing
        behind it is worse. True if there was something to stop."""
        return self._stop_if_busy(ENDING)

    def _stop_if_busy(self, why: str) -> bool:
        status = self.machine.status()
        if not doing_something(status):
            return False
        log.warning('%s (%s, spindle %s): stopping it', why, status.state.value,
                    'on' if status.spindle.on else 'off')
        try:
            self.machine.stop()
        except MachineError as problem:
            log.error('The machine could not be stopped: %s', problem.message)
        return True

    def _look(self, status: MachineStatus) -> None:
        """Called with each status. The first one after the machine appears
        (at start, or back from a lost connection) is looked at: if it is doing
        something, that is stopped. On a thread of its own, because a listener
        may not call an action."""
        with self._seeing:
            if status.state == State.DISCONNECTED:
                self._unseen = True
                return
            first, self._unseen = self._unseen, False
            if not (first and doing_something(status)):
                return
            rescue = threading.Thread(target=self._stop_if_busy, args=(FOUND_BUSY,),
                                      name='found-busy', daemon=True)
            rescue.start()
            self._rescue = rescue   # only once started: settle_found joins it

    def settle_found(self, timeout: Optional[float] = None) -> None:
        """Wait for a machine that was found busy to have been stopped."""
        rescue = self._rescue
        if rescue is not None:
            rescue.join(timeout)

    def close(self) -> None:
        """Let go of everything but the machine: whoever made it closes it."""
        self.hold.close()
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self.hub.close()

    # --- Who this is ---

    def identity(self) -> AgentIdentity:
        return AgentIdentity(
            agent_id=self.settings.agent_id,
            agent_name=self.settings.name,
            agent_version=self.version,
            contract_version=CONTRACT_VERSION,
            machine_kind=self.machine.status().board.kind,
        )

    def info(self) -> AgentInfo:
        latest = self.latest_version
        return AgentInfo(
            agent=self.identity(), driver=self.control.driver, latest_version=latest,
            update_available=bool(latest) and self.version not in (DEV_VERSION, latest))

    def set_latest_version(self, latest: Optional[str]) -> None:
        """What the site says its agent version is. Pages are told if it changed."""
        if latest != self.latest_version:
            self.latest_version = latest
            self._tell_agent()

    def diagnostics(self) -> Diagnostics:
        """Everything worth pasting to whoever is helping. Never the machine key."""
        try:
            board_log = self.machine.board_log()
        except MachineError as problem:
            board_log = [f'(not available: {problem.message})']
        return Diagnostics(info=self.info(), status=self.machine.status(),
                           log=self.recent_log.lines(), board_log=board_log)

    def report(self, now: Optional[datetime] = None) -> StatusReport:
        """The status report for the site, as of now."""
        return build_report(self.machine.status(), self.identity(),
                            now or datetime.now(timezone.utc), job=self.job,
                            last_zero=self.zeros.latest)

    def _tell_site_of_zero(self, zero: WorkZero) -> None:
        if may_report(self.machine.status().board.kind, self.settings.site):
            self.outbox.add(self.settings.site, WORK_ZERO_OP, zero.model_dump(mode='json'))

    # --- Telling the streams ---

    def _tell_status(self, status: MachineStatus) -> None:
        self._look(status)
        self.zeros.hear(status)
        self.hub.publish(STATUS_EVENT, status.model_dump_json())

    def _tell_agent(self) -> None:
        self.hub.publish(AGENT_EVENT, json.dumps(self.info().model_dump(mode='json')))
