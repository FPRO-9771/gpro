"""The agent: one machine, who this agent is, and who is driving.

Everything the local API offers hangs off this object. It is given its machine
when it is made and never learns what is behind it.
"""
from datetime import datetime, timezone
import json
from typing import Callable, Optional

from machine.contract import CONTRACT_VERSION, Machine, MachineStatus
from machine.report import AgentIdentity, ReportJob, StatusReport, build_report
from machine.server import AGENT_VERSION
from machine.server.drive import Control, JogHold
from machine.server.events import Hub
from machine.server.ops import AgentInfo, build_registry
from machine.server.settings import AgentSettings

# The kinds of event a stream carries
STATUS_EVENT = 'status'   # the machine's status: a MachineStatus
AGENT_EVENT = 'agent'     # who this agent is and who is driving: an AgentInfo


class Agent:

    def __init__(self, machine: Machine, settings: AgentSettings,
                 version: str = AGENT_VERSION):
        self.machine = machine
        self.settings = settings
        self.version = version
        self.hub = Hub()
        self.control = Control(changed=self._tell_agent)
        self.hold = JogHold(machine)
        # The job being cut, when a cut was started from a job (unit 08 sets it)
        self.job: Optional[ReportJob] = None
        self.registry = build_registry(self)
        self._unsubscribe: Optional[Callable[[], None]] = None

    def start(self) -> 'Agent':
        """Begin following the machine."""
        if self._unsubscribe is None:
            self._unsubscribe = self.machine.subscribe(self._tell_status)
            self._tell_status(self.machine.status())
            self._tell_agent()
            self.hold.start()
        return self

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
        return AgentInfo(agent=self.identity(), driver=self.control.driver)

    def report(self, now: Optional[datetime] = None) -> StatusReport:
        """The status report for the site, as of now."""
        return build_report(self.machine.status(), self.identity(),
                            now or datetime.now(timezone.utc), job=self.job)

    # --- Telling the streams ---

    def _tell_status(self, status: MachineStatus) -> None:
        self.hub.publish(STATUS_EVENT, status.model_dump_json())

    def _tell_agent(self) -> None:
        self.hub.publish(AGENT_EVENT, json.dumps(self.info().model_dump(mode='json')))
