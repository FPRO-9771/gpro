"""``python -m machine``: choose the machine, then hand it to the command line.

    python -m machine --fake ...        the fake machine: the contract alone
    python -m machine --sim ...         the mapper on our simulated board
    python -m machine ...               the real board, found on USB
    python -m machine --port tcp://localhost:23230 ...   grblHAL's own simulator

Which machine each flag means is in ``machine/choose.py``.
"""
import sys

from machine.choose import MACHINES
from machine.cli import main

if __name__ == '__main__':
    sys.exit(main(sys.argv[1:], MACHINES))
