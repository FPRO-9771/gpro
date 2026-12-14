"""The contract tests' machine: a fixture, so every story runs on every
implementation of the contract.

Today that is the fake machine. Unit 03 adds the mapper on the simulator as a
second value of ``BENCHES``, and every story runs again unchanged.

A story may use only the ``Machine`` interface and the rig.
"""
from dataclasses import dataclass
from typing import Callable

import pytest

from machine.contract import Machine, MachineStatus, State
from machine.fake import FakeMachine, ManualClock
from machine.rig import Rig, Situation
from machine.rules import Policy

STEP = 0.05  # seconds of machine time between looks


@dataclass
class Bench:
    """A machine on the bench, with its rig."""
    machine: Machine
    rig: Rig

    def until(self, reached: Callable[[MachineStatus], bool],
              timeout: float = 120.0) -> MachineStatus:
        """Let time pass until the status satisfies ``reached``."""
        waited = 0.0
        while True:
            status = self.machine.status()
            if reached(status):
                return status
            assert waited < timeout, f'Still {status.state.value} after {timeout}s'
            self.rig.advance(STEP)
            waited += STEP

    def settle(self, timeout: float = 120.0) -> MachineStatus:
        """Let time pass until nothing is moving or running."""
        return self.until(
            lambda s: s.state not in (State.MOVING, State.RUNNING), timeout)

    def after(self, seconds: float) -> MachineStatus:
        self.rig.advance(seconds)
        return self.machine.status()


def _fake(situation: Situation, policy: Policy) -> Bench:
    fake = FakeMachine(situation=situation, policy=policy, clock=ManualClock())
    return Bench(machine=fake, rig=fake)


BENCHES = {'fake': _fake}


@pytest.fixture(params=sorted(BENCHES))
def make_bench(request):
    """Build a bench: ``make_bench(situation=..., policy=...)``."""
    made = []

    def make(situation: Situation = Situation(), policy: Policy = Policy()) -> Bench:
        bench = BENCHES[request.param](situation, policy)
        made.append(bench)
        return bench

    yield make
    for bench in made:
        bench.machine.close()


@pytest.fixture
def bench(make_bench) -> Bench:
    """A machine like ours as it is switched on: connected, still, never homed."""
    return make_bench()


@pytest.fixture
def homed(make_bench) -> Bench:
    """Homed, with work zero set on every axis: ready to run a program."""
    return make_bench(Situation(homed=True, work_zero_set=True))


@pytest.fixture
def zeroed(make_bench) -> Bench:
    """Never homed, work zero set by eye: how the machine is used today."""
    return make_bench(Situation(work_zero_set=True))
