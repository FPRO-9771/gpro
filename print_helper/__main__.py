"""Run the helper: python -m print_helper

Set GPRO_URL and PRINT_HELPER_KEY. PRINT_HELPER_DIR is where it keeps what it must remember,
~/.gpro-print-helper if unset.
"""
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from print_helper.helper import Gpro, Helper


def main() -> None:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    try:
        gpro = Gpro(os.environ['GPRO_URL'], os.environ['PRINT_HELPER_KEY'])
    except KeyError as missing:
        sys.exit(f'Set {missing.args[0]} first.')
    except ValueError as error:
        sys.exit(str(error))
    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    folder = Path(os.environ.get('PRINT_HELPER_DIR') or Path.home() / '.gpro-print-helper')
    Helper(gpro, folder).run(stop)


if __name__ == '__main__':
    main()
