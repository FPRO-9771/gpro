"""The mapper on the simulated board, for what only the mapper does. What it
shares with the fake machine is in ``tests/machine/contract/``."""
import time

import pytest

from machine.contract import State
from machine.mapper.simulated import SimulatedMachine
from machine.rig import Situation

SPEED = 20.0


@pytest.fixture
def make_machine():
    made = []

    def make(situation: Situation = Situation(work_zero_set=True), **given) -> SimulatedMachine:
        machine = SimulatedMachine(situation=situation, speed=SPEED, **given).start()
        made.append(machine)
        return machine

    yield make
    for machine in made:
        machine.close()


@pytest.fixture
def machine(make_machine) -> SimulatedMachine:
    """Connected, still, never homed, work zero set: ready to run a program."""
    return make_machine()


def until(machine: SimulatedMachine, reached, seconds: float = 20.0):
    """Wait (real seconds) until the status satisfies ``reached``."""
    deadline = time.monotonic() + seconds
    while True:
        status = machine.refresh()
        if reached(status):
            return status
        assert time.monotonic() < deadline, f'Still {status.state.value}'
        time.sleep(0.002)


def settle(machine: SimulatedMachine, seconds: float = 20.0):
    return until(machine, lambda s: s.state not in (State.MOVING, State.RUNNING), seconds)
