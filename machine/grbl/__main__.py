"""``python -m machine.grbl``: the bring-up kit. Below the contract.

    python -m machine.grbl ports               # every serial port, the likely board marked
    python -m machine.grbl console             # type lines, see every reply; all of it logged
    python -m machine.grbl capture             # guided: do each step, record what the board says
    python -m machine.grbl capture --list      # the steps, and which are done
    python -m machine.grbl replay <capture>    # what our code makes of a capture, with no board

``console`` and ``capture`` take ``--sim`` (our simulated board) or ``--port``
(a serial device, or ``tcp://localhost:<port>`` for grblHAL's own simulator).
With neither, the board is found by its USB identity.

These tools assume almost nothing about how the board behaves. They are not
``python -m machine``, which goes through the contract.
"""
import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from machine.grbl import protocol
from machine.grbl.capture import (
    GROUP_TITLES, STEP_NAMES, STEPS, Capture, CaptureFile, progress, replay, send_typed,
)
from machine.grbl.errors import MachineError
from machine.grbl.link import Link
from machine.grbl.sim import SimRig, SimTransport, SimulatedGrbl
from machine.grbl.transport import (
    TCP_PREFIX, SerialTransport, TcpTransport, Transport, find_board, list_ports,
)
from machine.rig import Rig

PORT_BUSY_HINT = ('If the GPRO agent is running on this computer it has the port: stop it '
                  'first (python -m machine.server stop).')
CONSOLE_HELP = ('Type a line to send it. /status /hold /resume /reset /stop /jogcancel '
                'send the real-time bytes; /note <text> writes a remark in the log; '
                '/quit leaves.')


def connect(args) -> Tuple[Transport, Optional[Rig], bool]:
    """The transport asked for, its rig if it has one, and whether it is pretend."""
    if args.sim:
        sim = SimulatedGrbl()
        transport = SimTransport(sim)
        return transport, SimRig(sim, transport), True
    if args.port and args.port.startswith(TCP_PREFIX):
        return TcpTransport(args.port), None, True
    return SerialTransport(args.port or find_board().device), None, False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog='python -m machine.grbl',
                                     description='The bring-up kit: talk to a grblHAL board.')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('ports', help='Every serial port, the likely board marked.')

    def board(command):
        command.add_argument('--sim', action='store_true', help='Our simulated board.')
        command.add_argument('--port', help='A serial device, or tcp://host:port.')

    console = commands.add_parser('console', help='A raw terminal to the board.')
    board(console)
    console.add_argument('--log', help='The traffic log. Default: traffic-<time>.log')

    capture = commands.add_parser('capture', help='Record what the board says, step by step.')
    board(capture)
    capture.add_argument('--file', default='machine-capture.json', help='The capture file.')
    capture.add_argument('--list', action='store_true', help='The steps, and which are done.')
    capture.add_argument('--only', nargs='+', metavar='STEP', choices=STEP_NAMES,
                         help='Run just these steps (again, if already done).')
    capture.add_argument('--redo', action='store_true', help='Run steps already done too.')
    capture.add_argument('--yes', action='store_true',
                         help='Ask nothing: run every scripted step, skip those needing '
                              'a person. Only for a pretend board.')
    capture.add_argument('--quiet', action='store_true', help='Do not show the traffic.')

    again = commands.add_parser('replay', help='Read a capture back through the parser.')
    again.add_argument('capture', help='A capture file.')
    again.add_argument('--step', help='Show only this step.')
    again.add_argument('--unknown', action='store_true',
                       help='Show only the lines the parser did not understand.')
    return parser


def main(argv: Optional[List[str]] = None, say: Callable[[str], None] = print,
         ask: Callable[[str], str] = input) -> int:
    args = build_parser().parse_args(argv)
    try:
        return {'ports': _ports, 'console': _console, 'capture': _capture,
                'replay': _replay}[args.command](args, say, ask)
    except MachineError as error:
        say(error.message)
        say(PORT_BUSY_HINT)
        return 1


def _ports(args, say, ask) -> int:
    ports = list_ports()
    if not ports:
        say('No serial ports found.')
    for port in ports:
        mark = '  <- likely the controller' if port.likely_board else ''
        say(f'{port.device}  {port.usb_id}  {port.description}{mark}')
    return 0


def _console(args, say, ask) -> int:
    transport, _, _ = connect(args)
    path = Path(args.log or f"traffic-{datetime.now().strftime('%Y%m%d-%H%M%S')}.log")

    def show(direction: str, text: str) -> None:
        if direction == '<':
            record = protocol.parse_line(text)
            say(f'  {text:<64} {protocol.describe(record) if record else ""}')
        elif direction != '>':
            say(f'  {direction} {text}')

    with path.open('a') as log:
        link = Link(transport, lambda record: None, traffic_log=log, poll_seconds=None,
                    on_traffic=show)
        link.start()
        say(f'Connected to {transport.name}. Logging to {path}.')
        say(CONSOLE_HELP)
        try:
            while True:
                typed = ask('').strip()
                if typed in ('/quit', '/exit'):
                    return 0
                send_typed(link, typed)
        except (EOFError, KeyboardInterrupt):
            return 0
        finally:
            link.stop()


def _capture(args, say, ask) -> int:
    file = CaptureFile(Path(args.file))
    if args.list:
        states = progress(file)
        group = None
        for step in STEPS:
            if step.group != group:
                group = step.group
                say(f'\n{GROUP_TITLES[group]}')
            say(f'  {states[step.name]:<8} {step.name:<26} {step.say}')
        return 0
    transport, rig, pretend = connect(args)
    if args.yes and not pretend:
        say('--yes is only for a pretend board (--sim, or a tcp:// port).')
        return 2
    capture = Capture(transport, file, say=say, ask=ask, rig=rig, pretend=pretend,
                      show_traffic=not args.quiet)
    recorded = capture.run(only=args.only, redo=args.redo, yes=args.yes)
    states = list(progress(file).values())
    say(f'\n{recorded} steps recorded this time. In {file.path}: '
        f"{states.count('done')} done, {states.count('skipped')} skipped, "
        f"{states.count('to do')} to do.")
    return 0


def _replay(args, say, ask) -> int:
    events = replay(CaptureFile(Path(args.capture)))
    if args.step:
        events = [event for event in events if event.step == args.step]
    unknown = [event for event in events if event.unknown]
    step = None
    for event in (unknown if args.unknown else events):
        if event.step != step:
            step = event.step
            say(f'\n== {step} ==')
        read = protocol.describe(event.record) if event.record else ''
        say(f'{event.time:8.3f} {event.direction} {event.text:<64} {read}')
    lines = sum(1 for event in events if event.direction == '<')
    say(f'\n{lines} lines from the board, {len(unknown)} not understood.')
    return 1 if unknown else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
