"""``python -m machine``: choose the machine, then hand it to the command line.

This is the one place that may know every kind of machine. Unit 03 adds the
simulator (``--sim``) and the real board here; ``machine/cli.py`` does not change.
"""
import sys

from machine.cli import main
from machine.fake import FakeMachine, RealClock


def _fake(args) -> FakeMachine:
    return FakeMachine(clock=RealClock(speed=args.speed)).start()


MACHINES = {'fake': _fake}

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:], MACHINES))
