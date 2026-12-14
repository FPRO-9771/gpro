"""``python -m machine.mapper replay <capture>``: what the contract's status would
have been through a capture, with no board.

The CNC half's own ``replay`` shows how each line was parsed. This shows the next
step up: the state, the problem, the inputs and the position that the GPRO half
would have been given. A capture holds no actions of ours, so the flags only
actions set (work zero, a program) stay as they start.
"""
import argparse
import sys
from pathlib import Path
from typing import Callable, List, Optional

from machine.contract import MachineKind, MachineStatus
from machine.grbl.capture import CaptureFile, replay
from machine.mapper.profile import OMIO_PICOBOB, Profile
from machine.mapper.status import StatusFolder


def summary(status: MachineStatus) -> str:
    """One status in a line: what the screen would have had to show."""
    parts = [status.state.value]
    if status.activity.value != 'none':
        parts.append(f'({status.activity.value})')
    if status.problem is not None:
        parts.append(f'problem {status.problem.kind.value}: "{status.problem.sentence}"'
                     + (f' [{status.problem.raw}]' if status.problem.raw else ''))
    active = [machine_input.name for machine_input in status.inputs if machine_input.active]
    if active:
        parts.append('inputs: ' + ', '.join(active))
    parts.append('at ' + ' '.join(f'{name}{value:g}' for name, value in status.position.items()))
    if status.spindle.on:
        parts.append(f'spindle {status.spindle.rpm:g}')
    if status.homed:
        parts.append('homed')
    return ' '.join(parts)


def replay_statuses(file: CaptureFile, profile: Profile = OMIO_PICOBOB,
                    only: Optional[str] = None) -> List[tuple]:
    """(step, seconds, the line from the board, the status after it) for every
    line that changed what the status says."""
    fold = StatusFolder(profile, kind=MachineKind.SIMULATED)
    changes, last, step = [], None, None
    for event in replay(file):
        if event.step != step:
            step, last = event.step, None       # say where each step starts
        if event.record is None:
            continue
        fold.hear(event.record)
        said = summary(fold.status())
        if said != last and only in (None, event.step):
            changes.append((event.step, event.time, event.text, said))
        last = said
    return changes


def main(argv: Optional[List[str]] = None, say: Callable[[str], None] = print) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m machine.mapper',
        description='What the mapper makes of what a board said.')
    commands = parser.add_subparsers(dest='command', required=True)
    command = commands.add_parser(
        'replay', help="The contract's status through a capture, with no board.")
    command.add_argument('capture')
    command.add_argument('--step', help='Only this step.')
    args = parser.parse_args(argv)

    path = Path(args.capture)
    if not path.exists():
        say(f'There is no capture at {path}')
        return 2
    step = None
    for name, seconds, text, said in replay_statuses(CaptureFile(path), only=args.step):
        if name != step:
            step = name
            say(f'\n{name}')
        say(f'  {seconds:7.3f}  {said}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
