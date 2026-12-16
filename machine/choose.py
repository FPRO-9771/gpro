"""Choosing the machine: the one place that may know every kind of machine.

The two ways of starting the agent, ``python -m machine`` (the command line) and
``python -m machine.server`` (the local API), both get their machine here, and
nothing else imports both sides of the contract.

    --fake              the fake machine: the contract alone
    --sim               the mapper on our simulated board
    (neither)           the real board, found on USB
    --port tcp://localhost:23230    grblHAL's own simulator
"""
from datetime import datetime
from typing import Optional, TextIO

from machine.contract import MachineKind
from machine.fake import FakeMachine, RealClock
from machine.grbl.transport import TCP_PREFIX, SerialTransport, TcpTransport, find_board
from machine.mapper.board import KNOWN_GOOD_FILE
from machine.mapper.machine import GrblMachine
from machine.mapper.simulated import SimulatedMachine
from machine.rig import Situation

CONNECT_SECONDS = 5.0
# A pretend machine has everything there is to try
PRETEND = Situation(has_probe=True)


def _fake(args) -> FakeMachine:
    return FakeMachine(situation=PRETEND, clock=RealClock(speed=args.speed)).start()


def _sim(args) -> SimulatedMachine:
    return SimulatedMachine(situation=PRETEND, speed=args.speed).start()


def real(args, traffic_log: Optional[TextIO] = None, wait: bool = True) -> GrblMachine:
    """The board on USB, or whatever ``--port`` names. Everything said either
    way goes to a traffic log: the one given, or a new file beside where the
    command was run.

    ``wait=False`` returns at once: the machine is ``disconnected`` until the
    board is found, and finds it by itself."""
    port = getattr(args, 'port', None)
    log = traffic_log or open(f"traffic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log", 'w')
    if port and port.startswith(TCP_PREFIX):
        # A network port is grblHAL's own simulator, never the machine
        machine = GrblMachine(lambda: TcpTransport(port), kind=MachineKind.SIMULATED,
                              traffic_log=log)
    else:
        machine = GrblMachine(lambda: SerialTransport(port or find_board().device),
                              known_good=KNOWN_GOOD_FILE, traffic_log=log)
    machine.start()
    if wait:
        machine.wait_until_connected(CONNECT_SECONDS)
    return machine


MACHINES = {'fake': _fake, 'sim': _sim, 'real': real}
