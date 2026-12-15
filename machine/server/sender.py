"""Status reports to the GPRO site, so every other computer can see the machine.

One small report (``machine/report.py``) is posted to the site:

- about every 30 seconds while nothing is running;
- every 2.5 seconds while a program runs or is paused;
- at once when what the machine is doing changes.

A report that cannot be sent is dropped: the next one says everything again.
A cut does not need the internet, and nothing here can hold the machine up.

The reports go with the **machine key**, which lets its holder post status
and nothing else. The site never sends anything back but "received": there is
no way for it to send a command.

A fake or simulated machine never reports to the live site: only to a copy of
the site on this computer.
"""
import json
import logging
import threading
import time
from typing import Callable, Optional, Tuple
from urllib import error, request
from urllib.parse import urlsplit

from machine.contract import MachineKind, MachineStatus, State
from machine.report import StatusReport
from machine.server.agent import Agent

log = logging.getLogger(__name__)

REPORT_OP = 'report_machine_status'
KEY_HEADER = 'X-Machine-Key'
BUSY_SECONDS = 2.5    # between reports while a program runs or is paused
IDLE_SECONDS = 30.0   # between reports otherwise
SEND_TIMEOUT = 5.0
LOCAL_HOSTS = ('localhost', '127.0.0.1')

# Sends one report; raises OSError when it could not be sent.
Post = Callable[[StatusReport], None]


def may_report(kind: MachineKind, site: str) -> bool:
    """Only a real machine reports to a site that is not on this computer."""
    return kind == MachineKind.REAL or urlsplit(site).hostname in LOCAL_HOSTS


def http_post(site: str, key: str) -> Post:
    """Post a report to the site's op, with the machine key."""
    url = f"{site.rstrip('/')}/api/ops/{REPORT_OP}"

    def post(report: StatusReport) -> None:
        body = json.dumps(report.model_dump(mode='json')).encode()
        call = request.Request(url, data=body, method='POST', headers={
            'Content-Type': 'application/json', KEY_HEADER: key})
        with request.urlopen(call, timeout=SEND_TIMEOUT) as response:
            response.read()

    return post


def _doing(status: MachineStatus) -> Tuple:
    """What a change in is worth telling the site at once."""
    program = status.program
    return (status.state, status.activity,
            status.problem.kind if status.problem else None,
            (program.name, program.outcome) if program else None)


class ReportSender:

    def __init__(self, agent: Agent, post: Optional[Post] = None,
                 clock: Callable[[], float] = time.monotonic):
        """Without ``post``, reports go to the agent's site with its machine
        key; with no key there is nothing to send them with, and none are sent."""
        self._agent = agent
        self._clock = clock
        settings = agent.settings
        if post is None and settings.machine_key:
            post = http_post(settings.site, settings.machine_key)
        self._post = post
        self._wake = threading.Condition()
        self._closing = False
        self._last_sent: Optional[float] = None
        self._last_doing: Optional[Tuple] = None
        self._failing = False
        self._thread: Optional[threading.Thread] = None
        self._unsubscribe: Optional[Callable[[], None]] = None

    @property
    def enabled(self) -> bool:
        status = self._agent.machine.status()
        return self._post is not None and may_report(status.board.kind,
                                                     self._agent.settings.site)

    # --- One look: is a report due, and if so send it ---

    def step(self) -> bool:
        """Send a report if one is due. True if one was sent (or tried)."""
        if not self.enabled:
            return False
        status = self._agent.machine.status()
        doing = _doing(status)
        now = self._clock()
        busy = status.state in (State.RUNNING, State.PAUSED)
        every = BUSY_SECONDS if busy else IDLE_SECONDS
        due = (self._last_sent is None or doing != self._last_doing
               or now - self._last_sent >= every)
        if not due:
            return False
        self._last_sent, self._last_doing = now, doing
        try:
            self._post(self._agent.report())
        except (OSError, error.URLError, ValueError) as problem:
            if not self._failing:
                log.warning('Status reports are not reaching the site: %s', problem)
            self._failing = True
        else:
            if self._failing:
                log.info('Status reports are reaching the site again')
            self._failing = False
        return True

    # --- Running ---

    def start(self) -> 'ReportSender':
        if self._thread is None:
            self._unsubscribe = self._agent.machine.subscribe(self._heard)
            self._thread = threading.Thread(target=self._keep, name='report-sender',
                                            daemon=True)
            self._thread.start()
        return self

    def close(self) -> None:
        with self._wake:
            self._closing = True
            self._wake.notify_all()
        if self._unsubscribe is not None:
            self._unsubscribe()
        if self._thread is not None:
            self._thread.join(timeout=SEND_TIMEOUT + 1.0)

    def _heard(self, status: MachineStatus) -> None:
        """A new status: wake the sender only if what the machine is doing changed."""
        if _doing(status) != self._last_doing:
            with self._wake:
                self._wake.notify_all()

    def _keep(self) -> None:
        while True:
            self.step()
            with self._wake:
                if self._closing:
                    return
                self._wake.wait(1.0)
                if self._closing:
                    return
