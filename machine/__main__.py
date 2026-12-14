"""``python -m machine``: choose the machine, then hand it to the command line.

This is the one place that may know every kind of machine.

    python -m machine --fake ...        the fake machine: the contract alone
    python -m machine --sim ...         the mapper on our simulated board
    python -m machine ...               the real board, found on USB
    python -m machine --port tcp://localhost:23230 ...   grblHAL's own simulator
"""
from datetime import datetime
import sys

from machine.cli import main
from machine.contract import MachineKind
from machine.fake import FakeMachine, RealClock
from machine.grbl.transport import TCP_PREFIX, SerialTransport, TcpTransport, find_board
from machine.mapper.board import KNOWN_GOOD_FILE
from machine.mapper.machine import GrblMachine
from machine.mapper.simulated import SimulatedMachine

CONNECT_SECONDS = 5.0


def _fake(args) -> FakeMachine:
    return FakeMachine(clock=RealClock(speed=args.speed)).start()


def _sim(args) -> SimulatedMachine:
    return SimulatedMachine(speed=args.speed).start()


def _real(args) -> GrblMachine:
    """The board on USB, or whatever ``--port`` names. Everything said either
    way goes to a traffic log beside where the command was run."""
    port = getattr(args, 'port', None)
    log = open(f"traffic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log", 'w')
    if port and port.startswith(TCP_PREFIX):
        # A network port is grblHAL's own simulator, never the machine
        machine = GrblMachine(lambda: TcpTransport(port), kind=MachineKind.SIMULATED,
                              traffic_log=log)
    else:
        machine = GrblMachine(lambda: SerialTransport(port or find_board().device),
                              known_good=KNOWN_GOOD_FILE, traffic_log=log)
    machine.start().wait_until_connected(CONNECT_SECONDS)
    return machine


MACHINES = {'fake': _fake, 'sim': _sim, 'real': _real}

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:], MACHINES))
