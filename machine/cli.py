"""The command line that drives a machine through the contract.

    python -m machine --fake status
    python -m machine --fake shell

Above the line: it is handed a ``Machine`` and calls nothing else. Which machine
(the fake, the simulated board, or the real one) is chosen in
``machine/__main__.py``, never here.

Each command does one action, then follows the status until the machine is still.
The flags a program needs (work zero, homed) live in the running process, so a
session of several commands is a ``shell``.
"""
import argparse
import json
import shlex
import threading
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional

from machine import compare, precut
from machine.contract import (
    CONTRACT_VERSION, Machine, MachineError, MachineStatus, OverrideKind, Program,
    ProgramOutcome, State,
)
from machine.rig import Rig

MachineFactory = Callable[[argparse.Namespace], Machine]

LOOK_EVERY = 0.05   # seconds between looks at the status while following
SAY_EVERY = 0.25    # seconds between lines printed while following
# Left out of each sample in a run file: they do not change during a run, and the
# file's first line has them.
STEADY_FIELDS = {'capabilities', 'actions', 'board', 'axes'}

AIR_RUN_QUESTIONS = (
    'Is the spindle empty: no tool in it?',
    'Is work zero set well above the table and everything on it?',
)


def build_parser(machines: List[str]) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m machine',
        description='Drive a CNC machine through the contract.')
    for name in machines:
        if name != 'real':
            parser.add_argument(f'--{name}', dest='machine', action='store_const',
                                const=name, help=f'Use the {name} machine.')
    parser.add_argument('--port', help='For the real machine: where its board is, if it '
                                       'is not found by itself.')
    parser.add_argument('--speed', type=float, default=1.0,
                        help='Run a pretend machine this many times faster.')
    commands = parser.add_subparsers(dest='command', required=True)
    _add_commands(commands)
    commands.add_parser('shell', help='Several commands on one machine, one after another.')
    compare.add_command(commands)
    return parser


def _add_commands(commands) -> None:
    status = commands.add_parser('status', help='What the machine says now.')
    status.add_argument('--watch', action='store_true', help='Keep showing it as it changes.')
    commands.add_parser('unlock', help='Clear an alarm.')
    home = commands.add_parser('home', help='Home every axis, or one.')
    home.add_argument('axis', nargs='?')
    commands.add_parser('stop', help='Stop everything; spindle off.')
    commands.add_parser('pause', help='Hold a program or a plain move.')
    commands.add_parser('resume', help='Carry on from a pause.')
    jog = commands.add_parser('jog', help='Move one axis by a distance.')
    jog.add_argument('axis')
    jog.add_argument('distance', type=float, help='Inches (degrees for a), signed.')
    jog.add_argument('--at', type=float, dest='jog_speed',
                     help='Inches a minute. Default: the careful speed.')
    zero = commands.add_parser('zero', help='Here is work zero, for these axes.')
    zero.add_argument('axes', nargs='+')
    zero_at = commands.add_parser(
        'zero-at', help='Work zero is at this machine position. Nothing moves.')
    zero_at.add_argument('position', nargs='+', metavar='axis=position',
                         help='e.g. x=-12.5 y=-8 (machine position, inches)')
    go_to = commands.add_parser(
        'goto', help='Lift to the top, then go to this machine position.')
    go_to.add_argument('x', type=float)
    go_to.add_argument('y', type=float)
    probe = commands.add_parser('probe', help='Set Z zero with the probe and its puck.')
    probe.add_argument('height', type=float, help="The puck's height, inches.")
    probe.add_argument('--down', type=float, default=1.0,
                       help='The furthest down to look for it, inches. Default: 1.')
    commands.add_parser('raise', help='Lift the tool to the top of its travel.')
    spindle = commands.add_parser('spindle', help='Spindle on at a speed, or off.')
    spindle.add_argument('rpm', help='RPM, or "off".')
    override = commands.add_parser('override', help='Feed or spindle override.')
    override.add_argument('kind', choices=[kind.value for kind in OverrideKind])
    override.add_argument('percent', type=int)
    check = commands.add_parser('check', help='The machine reads a program; nothing moves.')
    check.add_argument('file')
    check.add_argument('--dialect', help="Default: the machine's own.")
    run = commands.add_parser('run', help='Run a program, and write a run file.')
    run.add_argument('file')
    run.add_argument('--air', action='store_true',
                     help='An air run: asks the safety questions first.')
    run.add_argument('--out', help='The run file. Default: <program>.run.jsonl')
    run.add_argument('--dialect', help="Default: the machine's own.")
    settings = commands.add_parser('settings', help="The board's settings.")
    settings.add_argument('--save', action='store_true',
                          help='Save the current set as known-good.')
    raw = commands.add_parser('raw', help="Send one line in the board's own language.")
    raw.add_argument('line')
    commands.add_parser('log', help='The recent traffic with the board.')


# --- Showing the status ---

def describe(status: MachineStatus) -> str:
    """The whole status, for a person."""
    lines = [_headline(status)]
    lines.append('  work     ' + _positions(status, status.position))
    lines.append('  machine  ' + _positions(status, status.machine_position))
    zero = ' '.join(f"{name}:{'set' if is_set else '-'}"
                    for name, is_set in status.work_zero_set.items())
    lines.append(f"  homed: {_yes(status.homed)}   position trusted: "
                 f"{_yes(status.position_trusted)}   work zero  {zero}")
    spindle = f'{status.spindle.rpm:g} RPM' if status.spindle.on else 'off'
    lines.append(f'  spindle: {spindle}   feed: {status.feed:g} in/min')
    if status.overrides:
        lines[-1] += (f'   overrides: feed {status.overrides.feed}%, '
                      f'spindle {status.overrides.spindle}%')
    inputs = ', '.join(f"{i.name}{' (ON)' if i.active else ''}" for i in status.inputs)
    lines.append(f'  inputs: {inputs}')
    if status.program:
        lines.append('  ' + _program(status))
    refused = [f'{name} ({a.reason})' for name, a in status.actions.items() if not a.allowed]
    allowed = [name for name, a in status.actions.items() if a.allowed]
    lines.append('  allowed: ' + ', '.join(allowed))
    if refused:
        lines.append('  not now: ' + '; '.join(refused))
    lines.append(f'  {status.board.identity} ({status.board.kind.value})')
    return '\n'.join(lines)


def brief(status: MachineStatus) -> str:
    """One line, for following a move or a program."""
    text = f'{_headline(status):<28} {_positions(status, status.position)}'
    if status.program and status.program.outcome == ProgramOutcome.RUNNING:
        text += f'   line {status.program.line_reached}/{status.program.total_lines}'
    return text


def _headline(status: MachineStatus) -> str:
    text = status.state.value.capitalize()
    if status.activity.value not in ('none', status.state.value):
        text += f' ({status.activity.value})'
    if status.problem:
        text += f': {status.problem.sentence}'
        if status.problem.raw:
            text += f' [{status.problem.raw}]'
    return text


def _positions(status: MachineStatus, positions: Dict[str, float]) -> str:
    return '  '.join(f'{name} {positions[name]:9.4f}' for name in positions)


def _program(status: MachineStatus) -> str:
    program = status.program
    kind = 'check of' if program.is_check else 'program'
    about = '~' if program.line_approximate else ''
    return (f'{kind} {program.name}: line {about}{program.line_reached} of '
            f'{program.total_lines}, {program.outcome.value}')


def _yes(value: bool) -> str:
    return 'yes' if value else 'no'


# --- The session: one machine, any number of commands ---

class Session:

    def __init__(self, machine: Machine, parser: argparse.ArgumentParser,
                 say: Callable[[str], None] = print, ask: Callable[[str], str] = input,
                 speed: float = 1.0):
        self.machine = machine
        self.speed = speed  # How many times faster than life a pretend machine runs
        self.parser = parser
        self.say = say
        self.ask = ask

    def run(self, args: argparse.Namespace) -> int:
        """Do one command. Returns 0 if it went well."""
        try:
            return getattr(self, f"_{args.command.replace('-', '_')}")(args) or 0
        except MachineError as error:
            self.say(f'Refused: {error.message}')
            return 1

    def follow(self) -> int:
        """Show the status until the machine is still. Ctrl-C stops the machine."""
        said, last = 0.0, None
        try:
            while True:
                status = self.machine.status()
                still = status.state not in (State.MOVING, State.RUNNING)
                text = brief(status)
                if text != last and (still or time.monotonic() - said >= SAY_EVERY):
                    self.say(text)
                    said, last = time.monotonic(), text
                if still:
                    return 1 if status.problem else 0
                time.sleep(LOOK_EVERY)
        except KeyboardInterrupt:
            self.say('Stopping the machine')
            self.machine.stop()
            self.say(brief(self.machine.status()))
            return 1

    # --- Commands ---

    def _status(self, args) -> int:
        self.say(describe(self.machine.status()))
        if not getattr(args, 'watch', False):
            return 0
        end = self.machine.subscribe(lambda status: self.say(brief(status)))
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            return 0
        finally:
            end()

    def _unlock(self, args) -> int:
        self.machine.unlock()
        return self.follow()

    def _home(self, args) -> int:
        self.machine.home(args.axis)
        self.say('Homing: the machine says nothing until it ends')
        return self.follow()

    def _stop(self, args) -> int:
        self.machine.stop()
        return self.follow()

    def _pause(self, args) -> int:
        self.machine.pause()
        self.say(brief(self.machine.status()))

    def _resume(self, args) -> int:
        self.machine.resume()
        return self.follow()

    def _jog(self, args) -> int:
        speed = args.jog_speed or self.machine.status().capabilities.careful_speed
        self.machine.jog(args.axis, args.distance, speed)
        return self.follow()

    def _zero(self, args) -> int:
        self.machine.set_work_zero(args.axes)
        return self.follow()

    def _zero_at(self, args) -> int:
        position = {}
        for text in args.position:
            axis, _, value = text.partition('=')
            try:
                position[axis] = float(value)
            except ValueError:
                self.say(f'Write it as axis=position, e.g. x=-12.5: not "{text}"')
                return 1
        self.machine.set_work_zero_at(position)
        return self.follow()

    def _goto(self, args) -> int:
        self.machine.go_to(args.x, args.y)
        return self.follow()

    def _probe(self, args) -> int:
        self.machine.probe_z_zero(args.height, args.down)
        return self.follow()

    def _raise(self, args) -> int:
        self.machine.raise_z()
        return self.follow()

    def _spindle(self, args) -> int:
        if args.rpm.lower() == 'off':
            self.machine.spindle_off()
        else:
            self.machine.spindle_on(float(args.rpm))
        return self.follow()

    def _override(self, args) -> int:
        self.machine.set_override(OverrideKind(args.kind), args.percent)
        self.say(brief(self.machine.status()))

    def _check(self, args) -> int:
        self.machine.check_program(self._load(args))
        code = self.follow()
        self.say(_program(self.machine.status()))
        return code

    def _run(self, args) -> int:
        program = self._load(args)
        for line in precut.describe(program, self.machine.status()):
            self.say(line)
        if args.air and not self._air_run_confirmed():
            self.say('Not run')
            return 1
        out = Path(args.out) if args.out else Path(f'{Path(args.file).stem}.run.jsonl')
        with RunFile(out, self.machine, program, air=args.air,
                     speed=self.speed):
            self.machine.run_program(program)
            code = self.follow()
        status = self.machine.status()
        self.say(_program(status))
        self.say(f'Run file: {out}')
        return code if status.program.outcome == ProgramOutcome.FINISHED else 1

    def _settings(self, args) -> int:
        if args.save:
            self.machine.save_settings()
            self.say('Saved as the known-good set')
        for setting in self.machine.read_settings():
            unit = f' {setting.unit}' if setting.unit else ''
            mark = '   <- differs from known-good' if setting.differs else ''
            self.say(f'{setting.id:>10}  {setting.value}{unit}  ({setting.name}){mark}')

    def _raw(self, args) -> int:
        for line in self.machine.send_raw(args.line):
            self.say(line)

    def _log(self, args) -> int:
        for line in self.machine.board_log():
            self.say(line)

    def _shell(self, args) -> int:
        return Shell(self).loop()

    # --- Helpers ---

    def _load(self, args) -> Program:
        path = Path(args.file)
        dialect = args.dialect or self.machine.status().capabilities.dialect
        return Program(name=path.name, gcode=path.read_text(), dialect=dialect)

    def _air_run_confirmed(self) -> bool:
        self.say('An air run. The machine cannot know where the table is, so:')
        for question in AIR_RUN_QUESTIONS:
            if self.ask(f'  {question} [y/N] ').strip().lower() not in ('y', 'yes'):
                return False
        self.say('The spindle will start if the program says so.')
        return self.ask('  Start? [y/N] ').strip().lower() in ('y', 'yes')


class RunFile:
    """Every status while a program runs, with the time, one JSON object a line.

    The first line describes the run (with ``speed``: how many times faster than
    life a pretend machine ran) and carries a whole status; each line after is
    ``{"t": seconds since the start, "status": {...}}``. Unit 07's ``compare``
    reads it.
    """

    def __init__(self, path: Path, machine: Machine, program: Program, air: bool = False,
                 speed: float = 1.0):
        self._path = path
        self._speed = speed
        self._machine = machine
        self._program = program
        self._air = air
        self._lock = threading.Lock()
        self._file = None
        self._started = 0.0
        self._end = None

    def __enter__(self) -> 'RunFile':
        status = self._machine.status()
        self._file = self._path.open('w')
        self._write({'run': {
            'program': self._program.name,
            'dialect': self._program.dialect,
            'lines': len(self._program.gcode.splitlines()),
            'air': self._air,
            'speed': self._speed,
            'contract_version': CONTRACT_VERSION,
            'before': status.model_dump(mode='json'),
        }})
        self._started = time.monotonic()
        self._end = self._machine.subscribe(self._record)
        return self

    def __exit__(self, *exc) -> None:
        self._end()
        self._record(self._machine.status())
        with self._lock:
            self._file.close()
            self._file = None

    def _record(self, status: MachineStatus) -> None:
        self._write({'t': round(time.monotonic() - self._started, 3),
                     'status': status.model_dump(mode='json', exclude=STEADY_FIELDS)})

    def _write(self, record: dict) -> None:
        with self._lock:
            if self._file is not None:
                self._file.write(json.dumps(record) + '\n')


class Shell:
    """Commands typed one after another to the same machine. With a pretend
    machine, the rig's commands too."""

    RIG_HELP = """With a pretend machine:
  press <input> | release <input>     e.g. press e-stop, press "x/z limit"
  puck <machine z> | puck away        the probe's puck, its top at this height
  drop | restore                      the link to the board
  fail <action>                       make the next such action fail (fail home)
  fail-line <n>                       the next program is refused at line n"""

    def __init__(self, session: Session):
        self.session = session
        self.rig = session.machine if isinstance(session.machine, Rig) else None

    def loop(self) -> int:
        say = self.session.say
        say('Type a command (help for the list, quit to leave).')
        while True:
            try:
                line = self.session.ask('machine> ')
            except (EOFError, KeyboardInterrupt):
                return 0
            try:
                words = shlex.split(line)
            except ValueError as error:
                say(str(error))
                continue
            if not words:
                continue
            if words[0] in ('quit', 'exit'):
                return 0
            if words[0] == 'help':
                self.session.parser.print_help()
                if self.rig:
                    say(self.RIG_HELP)
                continue
            if self.rig and self._rig(words):
                say(brief(self.session.machine.status()))
                continue
            try:
                args = self.session.parser.parse_args(words)
            except SystemExit:
                continue  # argparse has said what was wrong
            if args.command == 'shell':
                continue
            self.session.run(args)

    def _rig(self, words: List[str]) -> bool:
        """Do a rig command. False if it was not one."""
        command, rest = words[0], ' '.join(words[1:])
        try:
            if command == 'press' and rest:
                self.rig.press(rest)
            elif command == 'release' and rest:
                self.rig.release(rest)
            elif command == 'puck' and rest:
                self.rig.place_puck(None if rest == 'away' else float(rest))
            elif command == 'drop':
                self.rig.drop_link()
            elif command == 'restore':
                self.rig.restore_link()
            elif command == 'fail' and rest:
                self.rig.fail_next(rest)
            elif command == 'fail-line' and rest:
                self.rig.fail_program_at(int(rest))
            else:
                return False
        except (KeyError, ValueError) as error:
            self.session.say(str(error).strip("'"))
        return True


def main(argv: Optional[List[str]], machines: Dict[str, MachineFactory],
         say: Callable[[str], None] = print, ask: Callable[[str], str] = input) -> int:
    """Run the command line. ``machines`` maps a name ("fake", "sim", "real") to
    what builds it; "real" is the one used when no flag is given."""
    parser = build_parser(sorted(machines))
    args = parser.parse_args(argv)
    if args.command == 'compare':
        return compare.command(args, say)  # Reads two files: no machine
    name = args.machine or 'real'
    if name not in machines:
        flags = ', '.join(f'--{other}' for other in sorted(machines))
        say(f'There is no {name} machine to use here. Choose one: {flags}.')
        return 2
    machine = machines[name](args)
    try:
        # The shell reads commands with a parser that has no machine flags.
        commands = argparse.ArgumentParser(prog='', add_help=False)
        _add_commands(commands.add_subparsers(dest='command', required=True))
        return Session(machine, commands, say, ask, speed=args.speed).run(args)
    finally:
        machine.close()
