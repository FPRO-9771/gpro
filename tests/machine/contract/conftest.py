"""The contract tests' machine: a fixture, so every story runs on every
implementation of the contract.

Two implementations (``BENCHES``): the fake machine, and the mapper on the
simulated board. Every story runs on both, unchanged.

- The fake runs on a clock that moves only when the rig's ``advance`` is called:
  exact, and no time passes.
- The simulated board runs on real time and threads, ``SIM_SPEED`` times faster
  than life. Its rig waits until the mapper has heard of each event.

A story may use only the ``Machine`` interface and the rig.
"""
from dataclasses import dataclass
from typing import Callable

import pytest

from machine.contract import Machine, MachineStatus, State
from machine.fake import FakeMachine, ManualClock
from machine.mapper.simulated import SimulatedMachine
from machine.rig import Rig, Situation
from machine.rules import Policy

STEP = 0.05  # seconds of machine time between looks
SIM_SPEED = 20.0  # how much faster than life the simulated board runs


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


def _mapper(situation: Situation, policy: Policy) -> Bench:
    machine = SimulatedMachine(situation=situation, policy=policy, speed=SIM_SPEED).start()
    return Bench(machine=machine, rig=machine)


BENCHES = {'fake': _fake, 'mapper': _mapper}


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
