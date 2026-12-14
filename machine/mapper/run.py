"""Sending a program: one line, wait for its reply, the next.

What grblHAL's own firmware showed on a desk shapes all of this
(``plans/machine-control/02-cnc-half.md``, "Found on the firmware on a desk"):

- The board's ``ok`` means a line was taken in, not carried out, and it takes in
  100 moves ahead of the tool. So the line reached is what the board reports
  (``Ln:``), never the line sent; and it reports that only for lines sent with an
  ``N`` number, so every line is sent with its own line number as ``N``.
- A program is finished when its last line has been answered **and** the board
  has gone idle. A dwell also reports idle, but holds back its ``ok`` until it is
  over, so idle after the last ``ok`` can be believed.
- After one refused line the board refuses every line after it, while the moves
  it had already taken in are still carried out. So on a refused line the machine
  is brought to rest as ``stop`` would, and the spindle turned off.

``ProgramRun.work`` runs on its own thread. Its ``host`` is the ``GrblMachine``,
through the few methods listed in ``Host``.
"""
import re
from typing import Callable, Dict, List, Optional, Protocol, Tuple

from machine.contract import Problem, ProblemKind, Program, ProgramOutcome, problem
from machine.grbl import protocol
from machine.grbl.errors import (
    AbandonedError, AlarmError, CommandError, MachineError as BoardError,
)

Ending = Tuple[ProgramOutcome, Optional[Problem]]

_OWN_NUMBER = re.compile(r'^\s*N\s*\d+\s*', re.IGNORECASE)


def numbered(text: str, number: int) -> Optional[str]:
    """A program line as it is sent: with its line number as ``N``, in place of
    any number of its own. None for a line with nothing in it to send."""
    body = _OWN_NUMBER.sub('', text).strip()
    if not body or body == '%':
        return None
    return f'N{number} {body}'


def override_bytes(table: Dict[str, bytes], now: int, wanted: int) -> List[bytes]:
    """The real-time bytes that take an override from ``now`` percent to
    ``wanted``. The board has no "set to": only back to 100, and steps of ten
    and of one."""
    if wanted == 100:
        return [table['reset']]
    change = wanted - now
    sign = '+' if change > 0 else '-'
    tens, ones = divmod(abs(change), 10)
    return [table[f'{sign}10']] * tens + [table[f'{sign}1']] * ones


class Job:
    """Something the mapper is working through on a thread of its own: a homing,
    or a program. ``stopping`` is set by ``stop``."""

    def __init__(self):
        self.stopping = False
        self.thread = None


class Host(Protocol):
    """What sending a program needs of the machine."""

    def send(self, line: str, timeout: Optional[float] = ...,
             allowed: Optional[Callable[[], bool]] = ...) -> list: ...

    def ask(self) -> None:
        """Hear a fresh status report."""

    def wait_for(self, reached: Callable[[], bool]) -> None:
        """Wait until ``reached``, looked at each time the board says something."""

    def program_live(self) -> bool:
        """Is the program still running, as far as the status knows: no alarm, no
        lost link, no restart has ended it."""

    def paused(self) -> bool: ...

    def answered(self, number: int) -> None: ...

    def all_answered(self) -> None: ...

    def at_rest(self) -> bool:
        """Has the board said it is idle, twice running, since ``all_answered``."""

    def alarmed_at(self, number: int, text: str) -> None: ...

    def refusal(self, error: CommandError) -> Problem: ...

    def come_to_rest(self, sent: bool = ...) -> None:
        """Stop what is moving, clear a refused line, leave check mode, spindle off."""

    def leave_check(self) -> None: ...

    def end_program(self, outcome: ProgramOutcome, why: Optional[Problem]) -> None: ...


class ProgramRun:

    def __init__(self, program: Program, is_check: bool):
        self.lines = program.gcode.splitlines()
        self.is_check = is_check

    def work(self, host: Host, job: Job) -> None:
        """Send the program and see it through to however it ends. By the time the
        status stops saying ``running``, nothing is moving and, unless it
        finished, the spindle is off."""

        def wanted() -> bool:
            return not job.stopping and host.program_live()

        outcome, why = ProgramOutcome.FAILED, None
        try:
            outcome, why = self._send_all(host, wanted)
            if outcome == ProgramOutcome.FINISHED and not self.is_check:
                # Every line has been taken in. Finished is when the motion ends.
                host.all_answered()
                host.wait_for(lambda: host.at_rest() or not wanted())
                if not wanted():
                    outcome = ProgramOutcome.STOPPED if job.stopping else ProgramOutcome.FAILED
            if job.stopping:
                outcome = ProgramOutcome.STOPPED
        finally:
            try:
                if outcome != ProgramOutcome.FINISHED:
                    # An alarm or a lost link has already stopped everything;
                    # otherwise it is for us to stop it.
                    if host.program_live():
                        host.come_to_rest(sent=job.stopping)
                elif self.is_check:
                    host.leave_check()
                host.ask()
            finally:
                host.end_program(outcome, why)

    def _send_all(self, host: Host, wanted: Callable[[], bool]) -> Ending:
        if self.is_check:
            try:
                host.send(protocol.CHECK_MODE)
                host.ask()
            except CommandError as error:
                return ProgramOutcome.FAILED, host.refusal(error)
            except BoardError:
                return ProgramOutcome.FAILED, None
        for number, text in enumerate(self.lines, 1):
            line = numbered(text, number)
            if line is not None:
                # A pause holds the lines back as well as the tool: it is the
                # only pause there is in a check, and during a dwell.
                host.wait_for(lambda: not host.paused() or not wanted())
                try:
                    host.send(line, timeout=None, allowed=wanted)
                except CommandError as error:
                    return ProgramOutcome.FAILED, problem(
                        ProblemKind.PROGRAM_ERROR,
                        f'The machine refused line {number} of the program',
                        raw=host.refusal(error).raw, line=number, line_text=text.strip())
                except AlarmError:
                    host.alarmed_at(number, text.strip())
                    return ProgramOutcome.FAILED, None
                except AbandonedError:
                    return ProgramOutcome.STOPPED, None
                except BoardError:
                    return ProgramOutcome.FAILED, None     # no reply, or the link
            host.answered(number)
        return ProgramOutcome.FINISHED, None
