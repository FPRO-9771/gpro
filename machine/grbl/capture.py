"""Capture: a guided session that records everything the board says.

Each **step** has a name, an instruction, and a short script: lines and real-time
bytes to send, pauses, and things for a person to do (press a switch). Everything
sent and received during the step is recorded with its time, under the step's
name, in one **capture file** (JSON).

- A capture can be stopped and carried on another day: the file says which steps
  are done.
- Steps that move anything come last, each asks first, and none is offered until
  the file holds a confirmation that the E-stop has been checked.
- ``replay`` runs a capture through the parser with no board attached.
- Captures are test data. Those in ``tests/machine/captures/`` are replayed by a
  test that fails on any line the parser does not know.

A capture assumes almost nothing about how the board behaves: it sends, waits a
while, and writes down what came back. It never raises on what the board says.
"""
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from machine.grbl import protocol
from machine.grbl.errors import MachineError
from machine.grbl.link import Link
from machine.grbl.protocol import Alarm, Error, Ok, StatusReport, Unknown, Welcome
from machine.grbl.transport import Transport
from machine.rig import Rig

FORMAT = 1
REPLY_SECONDS = 5.0
POLL_EVERY = 0.1

QUIET, INPUTS, MOTION, SPINDLE, PROGRAM = 'quiet', 'inputs', 'motion', 'spindle', 'program'
GROUP_TITLES = {
    QUIET: 'Nothing moves',
    INPUTS: 'Inputs, by hand',
    MOTION: 'Motion',
    SPINDLE: 'Spindle',
    PROGRAM: 'A program',
}
MOVES = (MOTION, SPINDLE, PROGRAM)

ESTOP_QUESTION = (
    'The steps from here on move the machine. Has the E-stop check in '
    'plans/machine-control/00-hardware.md, "Before anything moves", been done on '
    "this machine? Type 'confirmed' if so: ")


@dataclass(frozen=True)
class Step:
    name: str
    group: str
    say: str                  # what this step is for, shown before it
    script: Tuple[tuple, ...]


# --- Script actions ---

def line(text: str, timeout: float = REPLY_SECONDS) -> tuple:
    """Send a line and wait for its reply (ok, error, alarm) or the timeout."""
    return ('line', text, timeout)


def write(text: str) -> tuple:
    """Send a line and carry on without waiting."""
    return ('write', text)


def rt(byte: bytes) -> tuple:
    """Send a real-time byte."""
    return ('rt', byte)


def wait(seconds: float) -> tuple:
    return ('wait', seconds)


def poll(seconds: float, every: float = POLL_EVERY) -> tuple:
    """Ask for status again and again for this long."""
    return ('poll', seconds, every)


def idle(timeout: float = 30.0) -> tuple:
    """Ask for status until the board says Idle or Alarm, or the timeout."""
    return ('idle', timeout)


def stream(lines: List[str], every: float = 0.05) -> tuple:
    """Send lines one after another, each as soon as the last was answered, asking
    for status all the while."""
    return ('stream', tuple(lines), every)


def press(input_name: str) -> tuple:
    return ('press', input_name)


def release(input_name: str) -> tuple:
    return ('release', input_name)


def reopen(closed_for: float) -> tuple:
    """Close the port, wait, and open it again, as a stopped agent would."""
    return ('reopen', closed_for)


def by_hand(instruction: str) -> tuple:
    """The person does something at the machine while everything is recorded."""
    return ('by_hand', instruction)


def _square(count: int, numbered: bool = False, size: float = 2.0) -> List[str]:
    """A small relative square, ``count`` moves in all."""
    sides = [f'X{size:g}', f'Y{size:g}', f'X-{size:g}', f'Y-{size:g}']
    lines = [f'G1 {sides[i % 4]}' for i in range(count)]
    if numbered:
        lines = [f'N{(i + 1) * 10} {text}' for i, text in enumerate(lines)]
    return lines


RESET = rt(protocol.SOFT_RESET)
STATUS = rt(protocol.STATUS_QUERY)
RELATIVE, ABSOLUTE = line('G21 G91'), line('G90')

STEPS: Tuple[Step, ...] = (
    # --- Nothing moves ---
    Step('welcome', QUIET, 'Reset the board and see how it greets us.',
         (RESET, wait(1.5), STATUS, wait(0.3))),
    Step('build_info', QUIET, 'What the board calls itself.', (line('$I'),)),
    Step('settings', QUIET, 'Every setting.', (line('$$'),)),
    Step('setting_details', QUIET, 'What each setting is.', (line('$ES', 15),)),
    Step('alarm_codes', QUIET, 'What each alarm number means.', (line('$EA'),)),
    Step('error_codes', QUIET, 'What each error number means.', (line('$EE'),)),
    Step('offsets', QUIET, 'The saved work offsets.', (line('$#'),)),
    Step('modal_state', QUIET, 'The modes it is in.', (line('$G'),)),
    Step('idle_status', QUIET, 'Status reports while idle, for three seconds.', (poll(3.0),)),
    Step('wrong_line', QUIET,
         'A line that is not G-code, to see an error; then a good line, an empty '
         'line and the good line again, to see whether the error sticks.',
         (line('this is not g-code'), line('G4 P0'), line(''), line('G4 P0'))),
    Step('check_mode', QUIET,
         'Check mode on, a move (which must not happen), and off again.',
         (line('$C'), STATUS, wait(0.2), line('G91 G21 G1 X5 F100'), poll(0.5),
          line('G90'), line('$C'), wait(1.5), STATUS, wait(0.3))),
    Step('dwell', QUIET,
         'A dwell of P1, timed: one second, or one millisecond?',
         (line('G4 P1', 10), STATUS, wait(0.2))),
    Step('line_numbers', QUIET,
         'A dwell with an N number and one without: does the status report carry '
         'Ln:? (Needs "Line numbers" on in $10.)',
         (write('N120 G4 P0.8'), poll(1.2), write('G4 P0.8'), poll(1.2))),
    Step('status_for_a_minute', QUIET,
         'Status asked for ten times a second for a minute. Does the board ever go '
         'quiet, or answer late?',
         (poll(60.0),)),
    Step('status_after_opening', QUIET,
         'Close the port and open it again, nothing moving. Does opening reset the '
         'board? Does the first report say whether it is homed (H:) and give the '
         'work offset (WCO:)?',
         (reopen(2.0), STATUS, wait(0.3), poll(1.5))),
    Step('hold_during_dwell', QUIET,
         'A three second dwell with a feed hold after one second, and a resume two '
         'seconds later. Does the dwell wait? What state does the board report?',
         (write('G4 P3'), poll(1.0), rt(protocol.FEED_HOLD), poll(2.0),
          rt(protocol.CYCLE_START), poll(3.0), idle(10))),
    Step('zero_at_position', QUIET,
         'Work zero set at a machine position, not here (G10 L2 P0). Do the saved '
         'offsets and the next report show it? Then put back to nothing.',
         (line('G21 G10 L2 P0 X-10 Y-5'), poll(0.5), line('$#'),
          line('G21 G10 L2 P0 X0 Y0'), poll(0.5))),
    Step('arc_off_circle', QUIET,
         'In check mode, an arc whose end is a little off its circle.',
         (line('$C'), line('G21 G90 G17'), line('G2 X10 Y0.5 I5 J0 F100'), line(''),
          line('G2 X10 Y0 I5 J0 F100'), line('$C'), wait(1.5))),

    # --- Inputs, by hand ---
    Step('input_x_limit', INPUTS, 'The X limit switch: press, hold, release.',
         (press('X limit'), poll(1.0), release('X limit'), poll(0.5))),
    Step('input_z_limit', INPUTS, 'The Z limit switch: press, hold, release.',
         (press('Z limit'), poll(1.0), release('Z limit'), poll(0.5))),
    Step('input_y_limit', INPUTS, 'The Y limit switch: press, hold, release.',
         (press('Y limit'), poll(1.0), release('Y limit'), poll(0.5))),
    Step('input_estop', INPUTS,
         'The E-stop: press it, try to unlock while it is in, release it, unlock, reset.',
         (press('E-stop'), poll(1.0), line('$X'), poll(0.3), release('E-stop'), poll(0.5),
          line('$X'), poll(0.3), RESET, wait(1.5), line('$X'), STATUS, wait(0.3))),
    Step('input_probe', INPUTS, 'The probe, if one is wired: touch and let go.',
         (press('Probe'), poll(1.0), release('Probe'), poll(0.5))),
    Step('hard_limit_alarm', INPUTS,
         'Hard limits on ($21=1), then the X limit pressed, to see the alarm; then '
         'unlock, reset, unlock again, and hard limits off as they were.',
         (line('$21=1'), press('X limit'), poll(1.0), line('$X'), poll(0.3),
          release('X limit'), poll(0.3), line('$X'), poll(0.3), RESET, wait(1.5),
          line('$X'), line('$21=0'), STATUS, wait(0.3))),

    # --- Motion ---
    Step('jog_each_axis', MOTION,
         'A small jog on each axis, both ways: 2 mm, and 5 degrees on A.',
         tuple(action for axis, amount, feed in
               (('X', 2, 300), ('Y', 2, 300), ('Z', 2, 300), ('A', 5, 600))
               for sign in ('', '-')
               for action in (line(f'$J=G91 G21 {axis}{sign}{amount} F{feed}'), idle(10)))),
    Step('jog_cancel', MOTION,
         'A long jog (X +30 mm), cancelled after a second.',
         (line('$J=G91 G21 X30 F300'), poll(1.0), rt(protocol.JOG_CANCEL), poll(1.0),
          line('$J=G91 G21 X-5 F300'), idle(10))),
    Step('hold_during_jog', MOTION,
         'A jog (X +15 mm) with a feed hold part way, then a resume. Does the hold '
         'end the jog?',
         (line('$J=G91 G21 X15 F300'), poll(0.6), rt(protocol.FEED_HOLD), poll(1.0),
          rt(protocol.CYCLE_START), poll(1.0), rt(protocol.JOG_CANCEL), idle(10),
          line('$J=G91 G21 X-15 F300'), idle(15))),
    Step('hold_resume_move', MOTION,
         'A move (X +15 mm) with a feed hold part way, then a resume.',
         (RELATIVE, write('G1 X15 F300'), poll(0.8), rt(protocol.FEED_HOLD), poll(1.2),
          rt(protocol.CYCLE_START), idle(15), line('G1 X-15 F300'), idle(15), ABSOLUTE)),
    Step('stop_byte_during_move', MOTION,
         "A move (X +15 mm) ended with grblHAL's stop byte (0x19).",
         (RELATIVE, write('G1 X15 F300'), poll(0.8), rt(protocol.STOP), poll(1.5),
          line('$X'), line('G90'), STATUS, wait(0.3))),
    Step('reset_during_move', MOTION,
         'A move (X +15 mm) ended with a reset. Is the position kept? Is there an alarm?',
         (RELATIVE, write('G1 X15 F300'), poll(0.8), RESET, poll(2.0),
          line('$X'), STATUS, wait(0.3))),
    Step('feed_override', MOTION,
         'A move (X +20 mm) with the feed override taken down to 50 percent part way, '
         'then back to 100. Then a rapid back at 50 percent: is a rapid slowed too?',
         (RELATIVE, write('G1 X20 F300'), poll(1.0))
         + (rt(protocol.FEED_OVERRIDE['-10']),) * 5
         + (poll(2.0), rt(protocol.FEED_OVERRIDE['reset']), idle(20))
         + (rt(protocol.FEED_OVERRIDE['-10']),) * 5
         + (write('G0 X-20'), poll(1.0), rt(protocol.FEED_OVERRIDE['reset']), idle(20),
            ABSOLUTE)),
    Step('rotary_inches', MOTION,
         'A 10 degree move on A in millimetre mode, then in inch mode. Does inch '
         'mode multiply it by 25.4? (See $376.)',
         (RELATIVE, line('G1 A10 F720'), idle(20), line('G20'), line('G1 A10 F720'),
          idle(60), line('G21'), line('G1 A-20 F720'), idle(60), ABSOLUTE)),
    Step('home_x', MOTION,
         'Home X alone, asking for status all the while (expect silence).',
         (write('$HX'), poll(3.0), idle(60), line('$X'), STATUS, wait(0.3))),
    Step('home_z', MOTION, 'Home Z alone.',
         (write('$HZ'), poll(3.0), idle(60), line('$X'), STATUS, wait(0.3))),
    Step('home_y', MOTION, 'Home Y alone.',
         (write('$HY'), poll(3.0), idle(60), line('$X'), STATUS, wait(0.3))),
    Step('home_all', MOTION, 'Home every axis with one command.',
         (write('$H'), poll(3.0), idle(120), line('$X'), STATUS, wait(0.3))),
    Step('homing_hold_and_reset', MOTION,
         'Homing X with a feed hold part way (expect it ignored), then a reset.',
         (write('$HX'), poll(0.7), rt(protocol.FEED_HOLD), poll(1.0), RESET, poll(2.0),
          line('$X'), STATUS, wait(0.3))),
    Step('stop_byte_during_homing', MOTION,
         "Homing X ended with grblHAL's stop byte (0x19), not a reset. Does homing "
         'listen to it? A reset follows in case it does not.',
         (write('$HX'), poll(0.7), rt(protocol.STOP), poll(2.0), RESET, poll(2.0),
          line('$X'), STATUS, wait(0.3))),
    Step('homing_fails', MOTION,
         'Homing that never finds its switch.',
         (by_hand('Arrange for the X switch not to be reached (see 09-bring-up.md), '
                  'then send $HX from the console and wait for the alarm.'),)),
    Step('soft_limit', MOTION,
         'A move past a soft limit.',
         (by_hand('With the machine homed and soft limits on ($20=1), jog past the end '
                  'of travel and see what is refused.'),)),
    Step('onto_limit_switch', MOTION,
         'A slow move onto a limit switch, with hard limits on.',
         (by_hand('With hard limits on ($21=1), jog slowly onto the X switch. Then '
                  'unlock and jog off it.'),)),
    # The probe (plans/machine-control/11-places-and-probe.md)
    Step('probe_no_touch', MOTION,
         'Feed Z down 5 mm looking for the probe, with nothing there. Is there an '
         'alarm? Does the ok wait for the end? Then back up.',
         (RELATIVE, write('G38.3 Z-5 F150'), idle(15), line('G0 Z5'), idle(15), ABSOLUTE)),
    Step('probe_touches', MOTION,
         'The puck under the bit and its clip on: feed Z down until it touches.',
         (by_hand('Clip the lead to the bit. Lift the puck to the bit and see the probe '
                  'input light. Put it down with the bit about 5 mm above it, a hand on '
                  'the E-stop. From the console: G21 G91, G38.3 Z-10 F75, then G0 Z5, '
                  'G90 and $#.'),)),
    Step('probe_already_touching', MOTION,
         'Ask for a probing move with the probe already touching. Is it refused, with '
         'an alarm, with nothing moving?',
         (by_hand('Hold the puck against the bit so that the probe input is lit. From the '
                  'console: G21 G91, G38.3 Z-1 F75. Then let go, $X and G90.'),)),
    Step('stop_during_probe', MOTION,
         "A probing move (Z -10 mm, nothing there) ended with grblHAL's stop byte.",
         (RELATIVE, write('G38.3 Z-10 F150'), poll(1.0), rt(protocol.STOP), poll(1.5),
          line(''), ABSOLUTE, STATUS, wait(0.3))),
    Step('close_port_during_move', MOTION,
         'Close the port during a long jog, cable left in, as a stopped agent would; '
         'open it again five seconds later. Did it carry on? Did opening reset it?',
         (line('$J=G91 G21 X25 F300'), poll(0.6), reopen(5.0), poll(2.0), idle(15),
          line('$J=G91 G21 X-25 F300'), idle(15))),

    # --- Spindle ---
    Step('spindle', SPINDLE, 'Spindle on at 6000 RPM, up to 8000, then off.',
         (line('M3 S6000'), poll(3.0), line('S8000'), poll(2.0), line('M5'), poll(2.0))),

    Step('spindle_waits_for_moves', SPINDLE,
         'Spindle on, a move (X +10 mm), and M5 sent while it is still moving. Does '
         'the spindle stay on until the move is done, and is the ok to M5 held back?',
         (RELATIVE, line('M3 S6000'), poll(1.0), write('G1 X10 F300'), write('M5'),
          poll(4.0), idle(10), line('G1 X-10 F300'), idle(15), ABSOLUTE)),
    Step('stop_byte_with_spindle', SPINDLE,
         'Spindle on, nothing moving, then the stop byte. Does it turn the spindle off?',
         (line('M3 S6000'), poll(1.5), rt(protocol.STOP), poll(2.0), line('M5'), STATUS,
          wait(0.3))),
    Step('stop_byte_move_and_spindle', SPINDLE,
         'Spindle on and a move (X +15 mm), ended with the stop byte. Is the spindle off?',
         (RELATIVE, line('M3 S6000'), poll(1.0), write('G1 X15 F300'), poll(0.8),
          rt(protocol.STOP), poll(2.0), line(''), line('M5'), line('G90'), STATUS, wait(0.3))),
    Step('spindle_off_while_held', SPINDLE,
         'Spindle on and a move (X +15 mm), held; then the spindle stop byte (0x9E), '
         'and a resume. Can the spindle be turned off during a pause, and does it '
         'come back before the move carries on?',
         (RELATIVE, line('M3 S6000'), poll(1.0), write('G1 X15 F300'), poll(0.8),
          rt(protocol.FEED_HOLD), poll(1.5), rt(protocol.SPINDLE_STOP), poll(2.0),
          rt(protocol.CYCLE_START), poll(1.5), idle(15), line('M5'),
          line('G1 X-15 F300'), idle(15), ABSOLUTE)),
    Step('spindle_in_alarm', SPINDLE,
         'Spindle on, then the E-stop. Does the board show the spindle off? Will it '
         'take M5 while it is locked?',
         (line('M3 S6000'), poll(1.0), press('E-stop'), poll(1.5), line('M5'),
          release('E-stop'), poll(0.5), RESET, wait(1.5), line('$X'), line('M5'), STATUS,
          wait(0.3))),

    # --- A program ---
    Step('program_dozen', PROGRAM, 'A dozen lines sent one after another: a 2 mm square.',
         (RELATIVE, line('F300'), stream(_square(12)), idle(30), ABSOLUTE)),
    Step('program_bad_line', PROGRAM,
         'The same with a bad line in the middle. What happens to the lines after it?',
         (RELATIVE, line('F300'),
          stream(_square(4) + ['G1 X2 Y'] + _square(4)), idle(30), line(''), ABSOLUTE)),
    Step('program_hold_and_reset', PROGRAM,
         'A feed hold and a resume part way through, then a reset.',
         (RELATIVE, line('F300'), write('G1 X10'), write('G1 Y10'), write('G1 X-10'),
          write('G1 Y-10'), poll(1.0), rt(protocol.FEED_HOLD), poll(1.0),
          rt(protocol.CYCLE_START), poll(1.0), RESET, poll(2.0), line('$X'), STATUS,
          wait(0.3))),
    Step('program_many_short_moves', PROGRAM,
         'Two hundred short numbered moves sent as fast as the board takes them: how '
         'far do the lines taken in run ahead of the line being carried out?',
         (RELATIVE, line('F300'), stream(_square(200, numbered=True, size=0.5), every=0.03),
          idle(60), ABSOLUTE)),
)

STEP_NAMES = [step.name for step in STEPS]


# --- The capture file ---

class CaptureFile:
    """Which steps are done, and everything the board said in each."""

    def __init__(self, path: Path):
        self.path = Path(path)
        if self.path.exists():
            self.data = json.loads(self.path.read_text())
        else:
            self.data = {'format': FORMAT, 'board': None, 'started': _now(),
                         'estop_confirmed': None, 'steps': {}}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(_dump(self.data))

    def done(self, name: str) -> bool:
        return name in self.data['steps'] and not self.data['steps'][name].get('skipped')

    def record(self, name: str, events: List[list], skipped: bool = False) -> None:
        self.data['steps'][name] = {'at': _now(), 'skipped': skipped, 'events': events}
        self.save()

    def events(self, name: str) -> List[list]:
        return self.data['steps'].get(name, {}).get('events', [])


def _dump(data: dict) -> str:
    """The capture as JSON a person can read and a diff can follow: one event a line."""
    head = {key: value for key, value in data.items() if key != 'steps'}
    text = json.dumps(head, indent=1)[:-2] + ',\n "steps": {'
    steps = []
    for name, step in data['steps'].items():
        about = {key: value for key, value in step.items() if key != 'events'}
        events = ',\n'.join('    ' + json.dumps(event) for event in step['events'])
        steps.append(f'\n  {json.dumps(name)}: {json.dumps(about)[:-1]}, "events": ['
                     + (f'\n{events}\n   ' if events else '') + ']}')
    return text + ','.join(steps) + '\n }\n}\n'


def _now() -> str:
    return datetime.now().isoformat(timespec='seconds')


# --- Running a capture ---

class Capture:
    """Runs steps against a board and writes the capture file.

    ``rig`` is given for a pretend board whose switches can be pressed from here;
    without it, a person is asked to press them. ``pretend`` says nothing can be
    hurt (a simulator), so the E-stop confirmation is not asked for.
    """

    def __init__(self, transport: Transport, file: CaptureFile,
                 say: Callable[[str], None] = print, ask: Callable[[str], str] = input,
                 rig: Optional[Rig] = None, pretend: bool = False,
                 show_traffic: bool = True):
        self.file = file
        self.say = say
        self.ask = ask
        self.rig = rig
        self.pretend = pretend
        self.show_traffic = show_traffic
        self._events: List[list] = []
        self._started = time.monotonic()
        self._replied = threading.Event()
        self._state: Optional[str] = None
        self.link = Link(transport, self._on_record, poll_seconds=None,
                         on_traffic=self._on_traffic)

    def run(self, only: Optional[List[str]] = None, redo: bool = False,
            yes: bool = False) -> int:
        """Run every step not yet done (or just ``only``). ``yes`` asks nothing
        that has a safe answer: scripted steps run, steps needing a person at the
        machine are skipped. Returns how many steps were recorded."""
        self.link.start()
        self.file.data['board'] = self.file.data['board'] or self.link.transport.name
        recorded = 0
        try:
            for step in STEPS:
                if only and step.name not in only:
                    continue
                if self.file.done(step.name) and not (redo or only):
                    continue
                if step.group in MOVES and not self._estop_confirmed():
                    self.say('Stopping here: nothing that moves is offered until the '
                             'E-stop has been checked.')
                    break
                choice = self._offer(step, yes)
                if choice == 'quit':
                    break
                if choice == 'skip':
                    self.file.record(step.name, [], skipped=True)
                    continue
                self._run_step(step)
                recorded += 1
        finally:
            self.link.stop()
        return recorded

    def _offer(self, step: Step, yes: bool) -> str:
        needs_person = any(
            action[0] == 'by_hand' or (action[0] in ('press', 'release') and not self.rig)
            for action in step.script)
        self.say(f'\n== {step.name} ({GROUP_TITLES[step.group]}) ==\n{step.say}')
        if yes:
            if needs_person:
                self.say('(skipped: it needs a person at the machine)')
                return 'skip'
            return 'run'
        warning = 'THIS MOVES THE MACHINE. ' if step.group in MOVES and not self.pretend else ''
        answer = self.ask(f'{warning}[Enter] do it   [s] skip   [q] stop here: ').strip().lower()
        return {'s': 'skip', 'q': 'quit'}.get(answer, 'run')

    def _estop_confirmed(self) -> bool:
        if self.file.data.get('estop_confirmed'):
            return True
        if self.pretend:
            self.file.data['estop_confirmed'] = {'at': _now(), 'by': 'a pretend board'}
        elif self.ask(ESTOP_QUESTION).strip().lower() == 'confirmed':
            self.file.data['estop_confirmed'] = {'at': _now(), 'by': 'typed at the capture'}
        else:
            return False
        self.file.save()
        return True

    def _run_step(self, step: Step) -> None:
        self._events = []
        self._started = time.monotonic()
        try:
            for action in step.script:
                getattr(self, f'_do_{action[0]}')(*action[1:])
            time.sleep(0.2)     # let the last replies arrive
        except MachineError as error:
            self._note(f'step ended early: {error.message}')
        self.file.record(step.name, self._events)

    # --- Actions ---

    def _do_line(self, text: str, timeout: float) -> None:
        self._replied.clear()
        self.link.write(text)
        if not self._replied.wait(timeout):
            self._note(f'no reply to "{text}" in {timeout:g} s')

    def _do_write(self, text: str) -> None:
        self.link.write(text)

    def _do_rt(self, byte: bytes) -> None:
        self.link.realtime(byte)

    def _do_wait(self, seconds: float) -> None:
        time.sleep(seconds)

    def _do_poll(self, seconds: float, every: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.link.realtime(protocol.STATUS_QUERY)
            time.sleep(every)

    def _do_idle(self, timeout: float) -> None:
        end = time.monotonic() + timeout
        self._state = None
        while time.monotonic() < end:
            self.link.realtime(protocol.STATUS_QUERY)
            time.sleep(POLL_EVERY)
            if self._state in ('Idle', 'Alarm'):
                return
        self._note(f'not idle after {timeout:g} s')

    def _do_stream(self, lines: Tuple[str, ...], every: float) -> None:
        sending = threading.Thread(
            target=lambda: [self._do_line(text, REPLY_SECONDS * 4) for text in lines])
        sending.start()
        while sending.is_alive():
            self.link.realtime(protocol.STATUS_QUERY)
            time.sleep(every)

    def _do_press(self, input_name: str) -> None:
        self._switch(input_name, 'press', 'Press and HOLD')

    def _do_release(self, input_name: str) -> None:
        self._switch(input_name, 'release', 'Release')

    def _switch(self, input_name: str, act: str, words: str) -> None:
        if self.rig:
            self._note(f'{act} {input_name} (by the rig)')
            getattr(self.rig, act)(input_name)
            return
        self.ask(f'  {words} the {input_name}, then press Enter: ')
        self._note(f'{act} {input_name} (by hand)')

    def _do_reopen(self, closed_for: float) -> None:
        self._note('closing the port')
        self.link.stop()
        time.sleep(closed_for)
        self._note('opening the port again')
        self.link.start()

    def _do_by_hand(self, instruction: str) -> None:
        self.say(f'  {instruction}')
        self.say('  Type lines to send them (/status /hold /resume /reset /jogcancel, '
                 '/note <text>); /done when finished.')
        while True:
            typed = self.ask('  capture> ').strip()
            if typed == '/done':
                return
            send_typed(self.link, typed)

    # --- Hearing the board ---

    def _on_traffic(self, direction: str, text: str) -> None:
        self._events.append([round(time.monotonic() - self._started, 3), direction, text])
        if self.show_traffic and not (text == '?' and direction == '>'):
            self.say(f'    {direction} {text}')

    def _on_record(self, record) -> None:
        if isinstance(record, StatusReport):
            self._state = record.state
        elif isinstance(record, (Ok, Error, Alarm, Welcome)):
            self._replied.set()

    def _note(self, text: str) -> None:
        self.link.note(text)


CONSOLE_BYTES = {
    '/status': protocol.STATUS_QUERY, '/hold': protocol.FEED_HOLD,
    '/resume': protocol.CYCLE_START, '/reset': protocol.SOFT_RESET,
    '/stop': protocol.STOP, '/jogcancel': protocol.JOG_CANCEL,
}


def send_typed(link: Link, typed: str) -> None:
    """Send what a person typed: a shortcut for a real-time byte, a note, or a
    line exactly as it is."""
    if typed in CONSOLE_BYTES:
        link.realtime(CONSOLE_BYTES[typed])
    elif typed.startswith('/note'):
        link.note(typed[5:].strip())
    else:
        link.write(typed)


# --- Reading a capture back ---

@dataclass(frozen=True)
class Replayed:
    step: str
    time: float
    direction: str
    text: str
    record: Optional[protocol.Record]  # for lines from the board

    @property
    def unknown(self) -> bool:
        return isinstance(self.record, Unknown)


def replay(file: CaptureFile) -> List[Replayed]:
    """Every event of a capture, with what the parser makes of each line from the
    board. No board needed."""
    result = []
    for name in list(STEP_NAMES) + [n for n in file.data['steps'] if n not in STEP_NAMES]:
        for at, direction, text in file.events(name):
            record = protocol.parse_line(text) if direction == '<' else None
            result.append(Replayed(name, at, direction, text, record))
    return result


def unknown_lines(file: CaptureFile) -> List[Replayed]:
    return [event for event in replay(file) if event.unknown]


def progress(file: CaptureFile) -> Dict[str, str]:
    """Each step's state: done, skipped or to do."""
    states = {}
    for step in STEPS:
        entry = file.data['steps'].get(step.name)
        states[step.name] = ('to do' if entry is None
                             else 'skipped' if entry.get('skipped') else 'done')
    return states
