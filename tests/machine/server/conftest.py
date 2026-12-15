"""The GPRO half's tests: the local API on the fake machine.

The fake runs on a clock that moves only when its rig's ``advance`` is called,
so nothing here waits for a machine.
"""
import http.client
import json
from typing import Any, Dict, Optional

import pytest

from machine.contract import MachineStatus, State
from machine.fake import FakeMachine, ManualClock
from machine.rig import Situation
from machine.server.agent import Agent
from machine.server.api import API, CLIENT_HEADER, LocalApi
from machine.server.ops import SOURCE_PAGE
from machine.server.settings import new_settings
from opcore import OpContext

SITE = 'https://gpro.test'
TAB = 'tab-one-0001'
OTHER_TAB = 'tab-two-0002'


class Desk:
    """An agent on a fake machine, with the ways a test reaches it."""

    def __init__(self, situation: Situation = Situation()):
        self.fake = FakeMachine(situation=situation, clock=ManualClock())
        self.settings = new_settings(site=SITE, machine_key='the-machine-key')
        self.agent = Agent(self.fake, self.settings).start()

    def run(self, name: str, data: Optional[Dict[str, Any]] = None, tab: Optional[str] = TAB):
        """Run an op as a page would, through the funnel."""
        return self.agent.registry.run_op(name, data, OpContext(source=SOURCE_PAGE, actor=tab))

    def status(self) -> MachineStatus:
        return self.fake.status()

    def after(self, seconds: float) -> MachineStatus:
        self.fake.advance(seconds)
        return self.fake.status()

    def settle(self, limit: float = 600.0) -> MachineStatus:
        """Let time pass until nothing is moving or running."""
        waited = 0.0
        while self.status().state in (State.MOVING, State.RUNNING):
            assert waited < limit, 'Still busy'
            self.fake.advance(0.05)
            waited += 0.05
        return self.status()

    def close(self) -> None:
        self.agent.close()
        self.fake.close()


@pytest.fixture
def make_desk():
    made = []

    def make(situation: Situation = Situation()) -> Desk:
        desk = Desk(situation)
        made.append(desk)
        return desk

    yield make
    for desk in made:
        desk.close()


@pytest.fixture
def desk(make_desk) -> Desk:
    """As the machine is switched on: connected, still, never homed."""
    return make_desk()


@pytest.fixture
def ready(make_desk) -> Desk:
    """Homed, with work zero set on every axis: ready to run a program."""
    return make_desk(Situation(homed=True, work_zero_set=True))


@pytest.fixture
def zeroed(make_desk) -> Desk:
    """Never homed, work zero set by eye: how the machine is used today."""
    return make_desk(Situation(work_zero_set=True))


class Browser:
    """Requests as a page of the site would make them, over real HTTP."""

    def __init__(self, port: int, origin: Optional[str] = SITE, tab: Optional[str] = TAB):
        self.port, self.origin, self.tab = port, origin, tab

    def request(self, method: str, path: str, body: Any = None,
                headers: Optional[Dict[str, str]] = None, host: Optional[str] = None,
                raw: Optional[bytes] = None):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        sent = {}
        if self.origin:
            sent['Origin'] = self.origin
        if self.tab:
            sent[CLIENT_HEADER] = self.tab
        if host:
            sent['Host'] = host
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
        if data is not None:
            sent['Content-Type'] = 'application/json'
        sent.update(headers or {})
        connection.request(method, path, body=data, headers=sent)
        response = connection.getresponse()
        text = response.read()
        connection.close()
        return response, (json.loads(text) if text else None)

    def op(self, name: str, data: Any = None):
        return self.request('POST', f'{API}/ops/{name}', body=data if data is not None else {})

    def get(self, path: str):
        return self.request('GET', f'{API}/{path}')


@pytest.fixture
def api(ready):
    server = LocalApi(ready.agent, port=0).start()
    yield server
    ready.agent.hub.close()
    server.close()


@pytest.fixture
def browser(api) -> Browser:
    return Browser(api.port)
