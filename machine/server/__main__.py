"""``python -m machine.server``: the agent, serving the local API.

    python -m machine.server                 the real board, found on USB
    python -m machine.server --fake          the fake machine
    python -m machine.server --sim           the mapper on our simulated board
    python -m machine.server --port tcp://localhost:23230    grblHAL's own simulator

    --site http://localhost:5000    answer to a local copy of the site, for this run
    --listen 8765                   the port of the local API, for this run
    --config FOLDER                 keep the agent's settings here, not in the usual place

The start-up file: the machine is chosen in ``machine/choose.py`` and handed to
the agent, which never learns what is behind it.
"""
import argparse
import logging
import os
from pathlib import Path
import sys
from typing import List, Optional

from machine.choose import MACHINES, real
from machine.server import platform, settings as agent_settings
from machine.server.agent import Agent
from machine.server.api import LocalApi
from machine.server.sender import ReportSender

# For developing: the machine key, without writing it into the settings file.
KEY_VARIABLE = 'GPRO_MACHINE_KEY'


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m machine.server',
        description='The GPRO machine agent: the local API on the shop laptop.')
    for name in sorted(MACHINES):
        if name != 'real':
            parser.add_argument(f'--{name}', dest='machine', action='store_const',
                                const=name, help=f'Use the {name} machine.')
    parser.add_argument('--port', help='For the real machine: where its board is, if it '
                                       'is not found by itself.')
    parser.add_argument('--speed', type=float, default=1.0,
                        help='Run a pretend machine this many times faster.')
    parser.add_argument('--site', help='The address of the GPRO site, for this run.')
    parser.add_argument('--listen', type=int, help='The port to listen on, for this run.')
    parser.add_argument('--config', type=Path,
                        help="Keep the agent's settings in this folder, for this run.")
    parser.add_argument('--verbose', action='store_true', help='Log every request.')
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format='%(asctime)s %(levelname)s %(message)s')
    home = platform.current()
    settings = agent_settings.load_or_create(args.config or home.config_dir())
    changes = {'site': args.site, 'port': args.listen,
               'machine_key': os.environ.get(KEY_VARIABLE)}
    settings = settings.model_copy(update={k: v for k, v in changes.items() if v})

    name = args.machine or 'real'
    if name == 'real':
        log_dir = home.log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        # The board may be off: the agent starts anyway and finds it later
        machine = real(args, traffic_log=open(log_dir / 'traffic.log', 'a'), wait=False)
    else:
        machine = MACHINES[name](args)

    agent = Agent(machine, settings).start()
    api = LocalApi(agent)
    sender = ReportSender(agent).start()
    kind = machine.status().board.kind.value
    logging.info('GPRO machine agent "%s" (%s machine) is listening on '
                 'http://localhost:%s for %s', settings.name, kind, api.port, api.origin)
    if not sender.enabled:
        logging.info('Status reports are off: %s', 'no machine key' if not settings.machine_key
                     else f'a {kind} machine does not report to {settings.site}')
    try:
        api.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sender.close()
        api.close()
        agent.close()
        machine.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
