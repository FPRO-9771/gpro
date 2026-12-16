"""Translating up: what the board says, folded into the contract's status.

``StatusFolder`` holds everything the mapper knows about the machine: what the
board last said (in its own words), and what only the mapper can remember (was it
homed, is the position trusted, which axes have their zero, the program being
run). Records from the CNC half go in through ``hear``; the mapper notes what it
did (``homing_started``, ``zero_set``, ``program_started``...); ``status()`` gives
the ``MachineStatus``.

Pure: no port, no threads, no clock but the one it is given. So a capture can be
replayed through it (``python -m machine.mapper replay``), and every row of the
translation table has a test.

The table it implements is in ``plans/machine-control/03-mapper.md``,
"Translating up".
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional, Tuple

from machine import rules
from machine.contract import (
    Activity, Axis, AxisKind, BoardInfo, Capabilities, InputKind, MachineInput,
    MachineKind, MachineStatus, OverrideKind, Overrides, Problem, ProblemKind, Program,
    ProgramOutcome, ProgramProgress, Spindle, State, problem,
)
from machine.grbl.protocol import Alarm, Feedback, Record, StatusReport, Welcome
from machine.mapper.profile import Profile
from machine.rules import Policy
from src.utils.units import mm_to_inches

# The board's states, in its own words.
IDLE, RUN, JOG, HOME, HOLD, ALARM, CHECK = 'Idle', 'Run', 'Jog', 'Home', 'Hold', 'Alarm', 'Check'
# Nothing is moving in these (a held move is still, but there is more of it to come).
STILL = (IDLE, ALARM, CHECK)
MOVING = (RUN, JOG, HOME, HOLD)
HOLD_SLOWING = 1            # Hold:1 while slowing down; Hold:0 once stopped

AXIS_LETTERS = 'XYZABCUVW'  # the order a board reports positions in
# Reports in a row with the board running and no line number, before the line
# reached is called approximate.
REPORTS_BEFORE_APPROXIMATE = 5

NOT_FOUND = 'The control box was not found. Is it switched on, and is its cable plugged in?'
NOT_ANSWERING = 'The control box is connected but has not answered yet'
ESTOP_RELEASED = 'The E-stop was pressed. Unlock the machine to carry on'
LOCKED_NO_REASON = 'The machine is locked and has not said why'
STATE_NOT_KNOWN = 'The machine is in a state GPRO does not recognise'


@dataclass(frozen=True)
class Facts:
    """What the board says of itself, read once it is still (``board.facts_from``).
    Until then, these defaults: nothing known."""
    identity: str = 'grblHAL controller (not yet identified)'
    axes: Optional[str] = None              # axis letters, in the board's order
    report_inches: bool = False             # $13: positions and feed in inches
    travel: Dict[str, Optional[float]] = field(default_factory=dict)  # inches (degrees)
    top_speed: Dict[str, float] = field(default_factory=dict)         # a minute
    spindle_max: Optional[float] = None     # $30
    spindle_min: Optional[float] = None     # $31
    homing_enabled: bool = False            # $22
    pull_off_mm: float = 1.0                # $27: how far homing backs off the switch


@dataclass
class _Run:
    """The program being worked through, or the last one."""
    name: str
    total_lines: int
    is_check: bool
    started_at: datetime
    outcome: ProgramOutcome = ProgramOutcome.RUNNING
    answered: int = 0           # lines the board has taken in
    reached: int = 0            # the line it says it is carrying out
    line_seen: bool = False     # has it said which line, during this program
    stale_line: Optional[int] = None  # the number left showing from the program before
    silent_reports: int = 0     # reports while running that named no line


class StatusFolder:

    def __init__(self, profile: Profile, policy: Policy = Policy(),
                 kind: MachineKind = MachineKind.REAL,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.profile = profile
        self.policy = policy
        self.kind = kind
        self._now = now
        self.facts = Facts()
        self.alarm_texts: Dict[int, str] = {}   # the board's own words for its numbers
        self.error_texts: Dict[int, str] = {}

        # The link
        self.link_up = False
        self.ever_connected = False
        self.link_problem: Optional[Problem] = None

        # What the board last said
        self.board_state: Optional[str] = None
        self.substate: Optional[int] = None
        self.mpos: Dict[str, float] = {}        # inches (degrees), by axis name
        self.wco: Dict[str, float] = {}
        self.feed = 0.0
        self.rpm = 0.0
        self.spindle_on = False
        self.pins = ''
        self.overrides = {OverrideKind.FEED: 100, OverrideKind.SPINDLE: 100}
        self.alarm_code: Optional[int] = None
        self.last_line: Optional[int] = None    # Ln: as last reported
        self.reports = 0                        # status reports heard, ever
        self.idle_streak = 0                    # status reports in a row saying Idle

        # What only the mapper can remember
        self.homed = False
        self.trusted = False
        self.zero: Dict[str, bool] = {}
        self.axes_homed: set = set()
        self.homing = False                     # a homing we asked for is under way
        self.sequence = False                   # a move made of several lines is under way
        self.hold_asked = False                 # it, or the program, has been asked to pause
        self.problem: Optional[Problem] = None  # a problem while ready
        self.alarm_detail: Optional[Problem] = None  # a more exact problem for this alarm
        self.run: Optional[_Run] = None
        self._may_vouch = False                 # may the board's "homed" be believed
        self._restart_expected = False

    # --- The link ---

    def opened(self) -> None:
        """The port is open; nothing has been heard yet."""
        if not self.ever_connected:
            self.link_problem = problem(ProblemKind.LINK_LOST, NOT_ANSWERING,
                                        raw='port open, no status report yet')

    def not_found(self, raw: str) -> None:
        """The port could not be opened."""
        sentence = None if self.ever_connected else NOT_FOUND
        self.link_problem = problem(ProblemKind.LINK_LOST, sentence, raw=raw)

    def lost(self, raw: str) -> None:
        """The link dropped. The machine may be doing anything: nothing it told us
        before can be relied on."""
        self.link_up = False
        self.link_problem = problem(ProblemKind.LINK_LOST, raw=raw)
        self._end_run(ProgramOutcome.FAILED)
        self.lose_position()
        self.homed = False
        self.hold_asked = False
        self.board_state = self.substate = self.alarm_code = self.alarm_detail = None
        self.feed = 0.0

    # --- What the board says ---

    def hear(self, record: Record) -> None:
        if isinstance(record, StatusReport):
            self._report(record)
        elif isinstance(record, Alarm):
            self._alarmed(record.code)
        elif isinstance(record, Welcome):
            self._restarted()
        elif isinstance(record, Feedback):
            self._feedback(record)
        # Ok and Error answer a line, and belong to whoever sent it. Unknown lines
        # are in the traffic log, as every line is.

    def _report(self, report: StatusReport) -> None:
        self.reports += 1
        if not self.link_up:
            self.link_up = self.ever_connected = True
            self.link_problem = self.problem = None
            self._may_vouch = True
        was = self.board_state
        self.board_state, self.substate = report.state, report.substate

        if report.work_offset is not None:
            self.wco = self.positions(report.work_offset)
        if report.machine_position is not None:
            self.mpos = self.positions(report.machine_position)
        elif report.work_position is not None:
            work = self.positions(report.work_position)
            self.mpos = {name: value + self.wco.get(name, 0.0) for name, value in work.items()}
        if report.feed is not None:
            self.feed = self._length(report.feed)
        if report.spindle_speed is not None:
            self.rpm = report.spindle_speed
        accessories = report.extra.get('A')
        if accessories is not None:
            self.spindle_on = any(letter in accessories for letter in 'SC')
        elif report.spindle_speed is not None:
            self.spindle_on = report.spindle_speed > 0
        self.pins = report.pins or ''   # a report that lists no pins means none is active
        if report.overrides:
            self.overrides[OverrideKind.FEED] = report.overrides[0]
            if len(report.overrides) > 2:
                self.overrides[OverrideKind.SPINDLE] = report.overrides[2]

        if report.state == ALARM:
            if was != ALARM:
                self._alarmed(report.substate)
            elif self.alarm_code is None:
                self.alarm_code = report.substate
        elif was == ALARM:
            self.alarm_code = self.alarm_detail = None
        if report.homed:
            self._board_says_homed()
        self.idle_streak = self.idle_streak + 1 if report.state == IDLE else 0
        if report.line is not None:
            self.last_line = report.line
        self._line_reached(report)

    def _alarmed(self, code: Optional[int]) -> None:
        """The board has locked itself. Whatever was under way has ended."""
        self.board_state, self.substate = ALARM, code
        if code is not None:
            self.alarm_code = code
        if self.profile.alarm(code).position_lost:
            self.lose_position()
        self._end_run(ProgramOutcome.FAILED)
        self.hold_asked = False

    def _restarted(self) -> None:
        """The board's welcome line: it has restarted. If it was moving, it stopped
        dead, and its position is not believed whether or not it raised an alarm."""
        if self._restart_expected:
            self._restart_expected = False
            return
        cutting = self.run_live() and not self.run.is_check
        if self.board_state in MOVING or self.homing or cutting:
            self.lose_position()
        self._end_run(ProgramOutcome.FAILED)
        self.hold_asked = False

    def _feedback(self, record: Feedback) -> None:
        pass    # messages are in the traffic log; nothing in the status hangs on one

    def _board_says_homed(self) -> None:
        """The board vouches for its homing (``H:1``). Believed for ``homed`` at
        any time; for the position only until we have seen it lost ourselves."""
        self.homed = True
        self.axes_homed = set(self.profile.homing_order)
        if self._may_vouch and self.board_state != ALARM:
            self.trusted = True

    def _line_reached(self, report: StatusReport) -> None:
        run = self.run
        if run is None or run.outcome != ProgramOutcome.RUNNING or run.is_check:
            return
        line = report.line
        if line is None or (not run.line_seen and line == run.stale_line):
            if report.state == RUN and not run.line_seen:
                run.silent_reports += 1
            return
        if 1 <= line <= run.total_lines:
            run.line_seen = True
            run.reached = max(run.reached, line)

    # --- What the mapper did ---

    def accepted(self) -> None:
        """An action was accepted: a problem shown while ready has been seen."""
        self.problem = None

    def refuse(self, why: Problem) -> None:
        """The board refused what the rules allowed, or something else went wrong
        after an action was accepted."""
        self.problem = why

    def homing_started(self) -> None:
        self.homing = True
        self.alarm_code = self.alarm_detail = None

    def axis_homed(self, letter: Optional[str]) -> None:
        """One axis found its switch (None: the board homed them all at once)."""
        self.axes_homed |= set(self.profile.homing_order) if letter is None else {letter.upper()}
        if self.axes_homed >= set(self.profile.homing_order):
            self.homed = self.trusted = True

    def homing_ended(self) -> None:
        self.homing = False

    def zero_set(self, names: List[str]) -> None:
        """Work zero was set here on these axes."""
        self.zero_set_at({name.lower(): self.mpos.get(name.lower()) for name in names})

    def zero_set_at(self, position: Dict[str, Optional[float]]) -> None:
        """Work zero was set at this machine position (inches, degrees)."""
        for name, value in position.items():
            self.zero[name.lower()] = True
            if value is not None:
                self.wco[name.lower()] = value

    def sequence_started(self) -> None:
        self.sequence, self.hold_asked = True, False

    def sequence_ended(self) -> None:
        self.sequence = self.hold_asked = False

    def lose_zero(self) -> None:
        self.zero = {}

    def lose_position(self) -> None:
        """The machine no longer knows where it is: an alarm from a switch or the
        E-stop, a reset while moving, a dropped link. ``homed`` is left as it was."""
        self.trusted = False
        self.axes_homed = set()
        self.zero = {}
        self._may_vouch = False

    def override_asked(self, kind: OverrideKind, percent: int) -> None:
        self.overrides[OverrideKind(kind)] = percent

    def expect_restart(self, expected: bool = True) -> None:
        """The next welcome line is our own doing (leaving check mode), not news."""
        self._restart_expected = expected

    def program_started(self, program: Program, is_check: bool) -> None:
        self.run = _Run(name=program.name, total_lines=len(program.gcode.splitlines()),
                        is_check=is_check, started_at=self._now(), stale_line=self.last_line)
        self.hold_asked = False

    def program_answered(self, number: int) -> None:
        """The board has taken in this line (and, in a check, read it)."""
        if self.run is not None:
            self.run.answered = number
            if self.run.is_check:
                self.run.reached = number

    def program_ended(self, outcome: ProgramOutcome, why: Optional[Problem] = None) -> None:
        """How the program ended, unless an alarm or a lost link has already said."""
        if not self.run_live():
            return
        if outcome == ProgramOutcome.FINISHED:
            self.run.reached = self.run.total_lines
        self._end_run(outcome)
        if why is not None:
            self.problem = why

    def run_live(self) -> bool:
        return self.run is not None and self.run.outcome == ProgramOutcome.RUNNING

    def _end_run(self, outcome: ProgramOutcome) -> None:
        if self.run_live():
            self.run.outcome = outcome
        self.hold_asked = False

    # --- The contract's status ---

    def status(self) -> MachineStatus:
        letters = self._letters(len(self.mpos) or None)
        names = [letter.lower() for letter in letters]
        state, activity = self.state()
        on = self.spindle_on and self.link_up
        status = MachineStatus(
            state=state, activity=activity, problem=self._problem(state),
            axes=[Axis(name=letter.lower(),
                       kind=AxisKind.ROTARY if letter in self.profile.rotary else AxisKind.LINEAR)
                  for letter in letters],
            position={name: round(self.mpos.get(name, 0.0) - self.wco.get(name, 0.0), 4)
                      for name in names},
            machine_position={name: round(self.mpos.get(name, 0.0), 4) for name in names},
            homed=self.homed, position_trusted=self.trusted,
            work_zero_set={name: bool(self.zero.get(name)) for name in names},
            inputs=self._inputs(),
            spindle=Spindle(on=on, rpm=self.rpm if on else 0.0),
            feed=round(self.feed, 2) if state in (State.MOVING, State.RUNNING) else 0.0,
            overrides=(Overrides(feed=self.overrides[OverrideKind.FEED],
                                 spindle=self.overrides[OverrideKind.SPINDLE])
                       if self.profile.has_overrides else None),
            program=self._progress(),
            capabilities=self._capabilities(names),
            board=BoardInfo(identity=self.facts.identity, kind=self.kind),
            as_of=self._now(),
        )
        return status.model_copy(update={'actions': rules.availability(status, self.policy)})

    def state(self) -> Tuple[State, Activity]:
        """The contract's state and activity, from the board's state and what we
        know we asked for."""
        if not self.link_up:
            return State.DISCONNECTED, Activity.NONE
        if self.homing:
            # The board answers nothing while it homes. Silence is not a lost link.
            return State.MOVING, Activity.HOMING
        board = self.board_state
        held = board == HOLD and self.substate != HOLD_SLOWING
        if self.run_live():
            activity = Activity.CHECKING if self.run.is_check else Activity.RUNNING
            # A dwell reports Idle, so Idle alone never means a program is over.
            if held or (self.hold_asked and board in (IDLE, CHECK)):
                return State.PAUSED, activity
            return State.RUNNING, activity
        if self.sequence and board in (IDLE, RUN, HOLD):
            # Idle between two of its lines is not the end of it
            if held or (self.hold_asked and board == IDLE):
                return State.PAUSED, Activity.MOVING
            return State.MOVING, Activity.MOVING
        if board == IDLE:
            return State.READY, Activity.NONE
        if board == ALARM:
            return State.ALARM, Activity.NONE
        if board == JOG:
            return State.MOVING, Activity.JOGGING
        if board == HOME:
            return State.MOVING, Activity.HOMING
        if board == RUN:
            return State.MOVING, Activity.MOVING
        if board == HOLD:
            return (State.PAUSED if held else State.MOVING), Activity.MOVING
        # Check with no program of ours, Door, Sleep, Tool, or one never heard of:
        # locked and visible, never guessed at.
        return State.ALARM, Activity.NONE

    def _problem(self, state: State) -> Optional[Problem]:
        if state == State.DISCONNECTED:
            return self.link_problem
        if state != State.ALARM:
            return self.problem
        if self.board_state != ALARM:
            raw = self.board_state if self.substate is None else f'{self.board_state}:{self.substate}'
            return problem(ProblemKind.UNKNOWN, STATE_NOT_KNOWN, raw=raw)
        if self.alarm_detail is not None:
            return self.alarm_detail
        return self.alarm_problem()

    def alarm_problem(self, line: Optional[int] = None, line_text: Optional[str] = None,
                      sentence: Optional[str] = None) -> Problem:
        """The problem for the alarm the board is in, from the profile's table."""
        code = self.alarm_code
        estop_in = self._active(InputKind.ESTOP)
        if code is None:
            if estop_in:
                return problem(ProblemKind.ESTOP, raw='Alarm, with the E-stop input active')
            return problem(ProblemKind.UNKNOWN, LOCKED_NO_REASON, raw='Alarm')
        meaning = self.profile.alarm(code)
        text = self.alarm_texts.get(code)
        raw = f'ALARM:{code}' + (f' {text}' if text else '')
        sentence = sentence or meaning.sentence
        if meaning.kind == ProblemKind.ESTOP and not estop_in:
            sentence = ESTOP_RELEASED
        return problem(meaning.kind, sentence, raw=raw, line=line, line_text=line_text)

    def refusal(self, code: int, line: str) -> Problem:
        """The problem for an ``error:N`` the board gave to a command of ours."""
        meaning = self.profile.error(code)
        text = self.error_texts.get(code)
        raw = f'error:{code}' + (f' {text}' if text else '') + f" (to '{line}')"
        return problem(meaning.kind, meaning.sentence, raw=raw)

    def _inputs(self) -> List[MachineInput]:
        known = ''
        inputs = []
        for wiring in self.profile.wired_inputs():
            known += wiring.pins
            inputs.append(MachineInput(name=wiring.name, kind=wiring.kind,
                                       active=any(pin in self.pins for pin in wiring.pins)))
        # A pin letter the profile has no name for is shown by its letter.
        inputs += [MachineInput(name=pin, kind=InputKind.OTHER, active=True)
                   for pin in self.pins if pin not in known]
        return inputs

    def _active(self, kind: InputKind) -> bool:
        return any(pin in self.pins for wiring in self.profile.wired_inputs()
                   if wiring.kind == kind for pin in wiring.pins)

    def _progress(self) -> Optional[ProgramProgress]:
        run = self.run
        if run is None:
            return None
        approximate = (not run.is_check and not run.line_seen
                       and run.silent_reports >= REPORTS_BEFORE_APPROXIMATE)
        return ProgramProgress(
            name=run.name, total_lines=run.total_lines,
            line_reached=run.answered if approximate else run.reached,
            line_approximate=approximate, is_check=run.is_check,
            started_at=run.started_at, outcome=run.outcome)

    def _capabilities(self, names: List[str]) -> Capabilities:
        facts, profile = self.facts, self.profile
        # The spindle's own range, inside what the board will ask of it: the
        # board quietly holds a speed to its maximum ($30) rather than refuse it.
        lowest, highest = profile.spindle_range
        if facts.spindle_max:
            highest = min(highest, facts.spindle_max)
        lowest = min(max(lowest, facts.spindle_min or 0.0), highest)
        return Capabilities(
            can_home=facts.homing_enabled and bool(profile.homing_order),
            homes_one_axis_at_a_time=profile.homes_one_axis_at_a_time,
            has_probe=profile.has_probe, has_overrides=profile.has_overrides,
            can_check_program=profile.can_check_program, dialect=profile.dialect,
            travel={name: facts.travel.get(name) for name in names},
            # GUESS, as sim.py has it: once homed, machine positions run from
            # minus the travel up to 0 on each axis. To see on the board
            # (09-bring-up.md, "Numbers GPRO's settings are waiting for")
            table={name: [-facts.travel[name], 0.0] for name in names
                   if name not in self.profile.rotary.lower() and facts.travel.get(name)},
            spindle_range=[lowest, highest], careful_speed=profile.careful_speed,
            top_speed=dict(facts.top_speed or profile.top_speed),
            held_jog_step=self.policy.held_jog_step,
        )

    # --- Helpers ---

    def _letters(self, count: Optional[int] = None) -> str:
        """The axis letters, in the board's order."""
        letters = self.facts.axes or self.profile.axes
        if count is not None and count != len(letters):
            letters = AXIS_LETTERS[:count]  # the board has other axes than we expected
        return letters

    def positions(self, values: Tuple[float, ...]) -> Dict[str, float]:
        """A list of positions from the board, by axis name, in inches (degrees)."""
        return {letter.lower(): value if letter in self.profile.rotary else self._length(value)
                for letter, value in zip(self._letters(len(values)), values)}

    def _length(self, value: float) -> float:
        """A length or a speed from the board, in inches."""
        return value if self.facts.report_inches else mm_to_inches(value)
