"""``python -m machine.server``: the agent, serving the local API.

    python -m machine.server                 the real board, found on USB
    python -m machine.server --fake          the fake machine
    python -m machine.server --sim           the mapper on our simulated board
    python -m machine.server --port tcp://localhost:23230    grblHAL's own simulator

    --site http://localhost:5000    answer to a local copy of the site, for this run
    --listen 8765                   the port of the local API, for this run
    --config FOLDER                 keep the agent's settings here, not in the usual place

    python -m machine.server status          is it running; what is the machine doing
    python -m machine.server stop            stop the installed agent (frees the USB port)
    python -m machine.server start           run it again
    python -m machine.server setup           what the install script calls (service.py)

The start-up file: the machine is chosen in ``machine/choose.py`` and handed to
the agent, which never learns what is behind it.
"""
import argparse
import logging
from logging.handlers import RotatingFileHandler
import os
import signal
from pathlib import Path
import sys
from typing import List, Optional

from machine.choose import MACHINES, real
from machine.server import DEV_VERSION, platform, service, settings as agent_settings
from machine.server.agent import Agent
from machine.server.api import LocalApi
from machine.server.awake import KeepAwake
from machine.server.diagnostics import FORMAT
from machine.server.platform import PlatformError
from machine.server.sender import ReportSender
from machine.server.updates import UpdateCheck

# For developing: the machine key, without writing it into the settings file.
KEY_VARIABLE = 'GPRO_MACHINE_KEY'

RUN = 'run'
COMMANDS = (RUN, 'status', 'stop', 'start', 'setup')
LOG_FILE = 'agent.log'
LOG_BYTES = 2 * 1024 * 1024
LOG_FILES_KEPT = 5


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m machine.server',
        description='The GPRO machine agent: the local API on the shop laptop.')
    parser.add_argument('command', nargs='?', default=RUN, choices=COMMANDS,
                        help='What to do. With none, run the agent here.')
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
    setup = parser.add_argument_group('setup')
    setup.add_argument('--name', help='What this agent is called, e.g. "Shop laptop".')
    setup.add_argument('--python', type=Path,
                       help='The Python the installed agent runs with.')
    setup.add_argument('--home', type=Path,
                       help='The folder the installed agent runs in: its package.')
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    home = platform.current()
    folder = args.config or home.config_dir()
    try:
        if args.command == 'setup':
            if not (args.python and args.home):
                parser.error('setup needs --python and --home')
            settings = service.setup(
                home, folder, [str(args.python), '-m', 'machine.server'], args.home,
                site=args.site, name=args.name, port=args.listen,
                machine_key=os.environ.get(KEY_VARIABLE))
            print(f'The machine agent "{settings.name}" is set to run on this computer, '
                  f'for {settings.site}.')
            return 0
        if args.command != RUN:
            settings = agent_settings.load(folder) or agent_settings.new_settings()
            return getattr(service, args.command)(home, settings)
    except PlatformError as problem:
        print(problem, file=sys.stderr)
        return 1
    return run(args, home, folder)


def _log_to(log_dir: Path, verbose: bool, *more: logging.Handler) -> None:
    """To a file that is kept to a size, to the terminal if there is one, and
    wherever else."""
    log_dir.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(log_dir / LOG_FILE, maxBytes=LOG_BYTES,
                               backupCount=LOG_FILES_KEPT)
    handlers = [file, *more]
    if sys.stderr.isatty():
        # Not when the computer runs it: what it prints there is kept without limit
        handlers.append(logging.StreamHandler())
    for handler in handlers:
        handler.setFormatter(logging.Formatter(FORMAT))
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO, handlers=handlers)


def _interrupt(signum, frame):
    raise KeyboardInterrupt


def run(args, home: platform.Platform, folder: Path) -> int:
    """The agent itself, until it is stopped."""
    settings = agent_settings.load_or_create(folder)
    changes = {'site': args.site, 'port': args.listen,
               'machine_key': os.environ.get(KEY_VARIABLE)}
    settings = settings.model_copy(update={k: v for k, v in changes.items() if v})

    name = args.machine or 'real'
    log_dir = home.log_dir()
    log_dir.mkdir(parents=True, exist_ok=True)
    if name == 'real':
        # The board may be off: the agent starts anyway and finds it later
        machine = real(args, traffic_log=open(log_dir / 'traffic.log', 'a'), wait=False)
    else:
        machine = MACHINES[name](args)

    agent = Agent(machine, settings, folder=folder)
    _log_to(log_dir, args.verbose, agent.recent_log)
    agent.start()
    api = LocalApi(agent)
    sender = ReportSender(agent).start()
    awake = KeepAwake(machine, home.keep_awake).start()
    # A checkout of the repository has no version to compare
    updates = UpdateCheck(agent).start() if agent.version != DEV_VERSION else None
    kind = machine.status().board.kind.value
    logging.info('GPRO machine agent "%s" version %s (%s machine) is listening on '
                 'http://localhost:%s for %s', settings.name, agent.version, kind,
                 api.port, api.origin)
    if not sender.enabled:
        logging.info('Status reports are off: %s', 'no machine key' if not settings.machine_key
                     else f'a {kind} machine does not report to {settings.site}')
    # Being told to end (by whatever keeps the agent running) is the same as Ctrl-C:
    # the machine is stopped if it is doing anything, then everything is closed in
    # order, the machine last
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        api.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        agent.bring_to_rest()
        if updates:
            updates.close()
        awake.close()
        sender.close()
        api.close()
        agent.close()
        machine.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
