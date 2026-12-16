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

The same thread sends what is in the outbox (``outbox.py``): records that are
kept until the site has them, unlike a report.

A fake or simulated machine never reports to the live site: only to a copy of
the site on this computer.
"""
import json
import logging
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple
from urllib import error, request

from machine.contract import MachineStatus, State
from machine.report import KEY_HEADER, REPORT_OP, StatusReport  # noqa: F401
from machine.server.agent import Agent
from machine.server.outbox import Call, may_report

log = logging.getLogger(__name__)

BUSY_SECONDS = 2.5    # between reports while a program runs or is paused
IDLE_SECONDS = 30.0   # between reports otherwise
SEND_TIMEOUT = 5.0
RETRY_SECONDS = 30.0  # before records the site did not take are tried again

# Sends one report; raises OSError when it could not be sent.
Post = Callable[[StatusReport], None]


def http_call(site: str, key: str) -> Call:
    """Run one of the site's ops, with the machine key."""

    def call(op: str, data: Dict[str, Any]) -> None:
        sent = request.Request(
            f"{site.rstrip('/')}/api/ops/{op}", data=json.dumps(data).encode(),
            method='POST', headers={'Content-Type': 'application/json', KEY_HEADER: key})
        with request.urlopen(sent, timeout=SEND_TIMEOUT) as response:
            response.read()

    return call


def http_post(site: str, key: str) -> Post:
    """Post a report to the site's op, with the machine key."""
    call = http_call(site, key)
    return lambda report: call(REPORT_OP, report.model_dump(mode='json'))


def _doing(status: MachineStatus) -> Tuple:
    """What a change in is worth telling the site at once."""
    program = status.program
    return (status.state, status.activity,
            status.problem.kind if status.problem else None,
            (program.name, program.outcome) if program else None)


class ReportSender:

    def __init__(self, agent: Agent, post: Optional[Post] = None,
                 clock: Callable[[], float] = time.monotonic, call: Optional[Call] = None):
        """Without ``post``, reports (and, without ``call``, records) go to the agent's site with its machine
        key; with no key there is nothing to send them with, and none are sent."""
        self._agent = agent
        self._clock = clock
        settings = agent.settings
        if post is None and settings.machine_key:
            post = http_post(settings.site, settings.machine_key)
            call = call or http_call(settings.site, settings.machine_key)
        self._post = post
        self._call = call
        self._records_at: Optional[float] = None  # not before this, after a failure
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

    def send_records(self) -> None:
        """Send what the site has not been told, unless it was tried just now."""
        site, now = self._agent.settings.site, self._clock()
        if (self._call is None or not self.enabled
                or (self._records_at is not None and now < self._records_at)
                or not self._agent.outbox.waiting(site)):
            return
        sent = self._agent.outbox.send(site, self._call)
        self._records_at = None if sent else now + RETRY_SECONDS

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
            self.send_records()
            with self._wake:
                if self._closing:
                    return
                self._wake.wait(1.0)
                if self._closing:
                    return
