"""Run the helper: python -m print_helper

Installed (install.sh), PRINT_HELPER_HOME is where it lives and what it needs is in config.json
there. To try it by hand, set GPRO_URL and PRINT_HELPER_KEY instead.
"""
import json
import logging
import logging.handlers
import os
import signal
import sys
import threading
from pathlib import Path

from print_helper.helper import Gpro, Helper
from print_helper.updates import Updates


def main() -> None:
    home, updates = os.environ.get('PRINT_HELPER_HOME'), None
    if home:
        home = Path(home)
        config = json.loads((home / 'config.json').read_text())
        updates = Updates(home)
        handler = logging.handlers.RotatingFileHandler(home / 'log.txt', maxBytes=500_000, backupCount=2)
        folder = home
    else:
        config = {'url': os.environ.get('GPRO_URL'), 'key': os.environ.get('PRINT_HELPER_KEY')}
        if not all(config.values()):
            sys.exit('Set GPRO_URL and PRINT_HELPER_KEY first.')
        handler = logging.StreamHandler()
        folder = Path.home() / '.gpro-print-helper'
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s', handlers=[handler])

    stop = threading.Event()
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: stop.set())
    helper = Helper(Gpro(config['url'], config['key']), folder, updates=updates)
    threading.Thread(target=helper.watch, daemon=True).start()
    helper.run(stop)


if __name__ == '__main__':
    main()
