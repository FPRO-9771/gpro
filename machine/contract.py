"""The machine contract: one description of a CNC machine, in GPRO's words.

This is the line between the code that knows GPRO (above) and the code that knows
the controller board (below). ``plans/machine-control/contract.md`` is its
description; the two must not drift.

- Nothing here names a controller: no settings numbers, no pin letters, no alarm
  numbers, no board states.
- Everything above the line talks to the machine only through ``Machine`` and reads
  only ``MachineStatus``.
- Two things implement ``Machine``: the fake machine (``machine/fake.py``) and the
  mapper (``machine/mapper/``). One set of tests holds them to the same behaviour.

Imports: pydantic and the standard library only.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Callable, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

# Grows when the contract grows. The local API reports it, so a page can tell an
# older agent from a newer one.
CONTRACT_VERSION = '0.3'


# --- Words ---

class State(str, Enum):
    """The six states. Every screen on GPRO's side shows one of these."""
    DISCONNECTED = 'disconnected'  # the agent cannot talk to the board
    ALARM = 'alarm'                # locked; will not move until told
    READY = 'ready'                # still, and will accept an action
    MOVING = 'moving'              # a manual action: jog, home, a move
    RUNNING = 'running'            # working through a program
    PAUSED = 'paused'              # a move or a program is held


class Activity(str, Enum):
    """What the machine is doing within its state."""
    NONE = 'none'
    JOGGING = 'jogging'
    HOMING = 'homing'
    MOVING = 'moving'              # a plain move, such as raise_z
    CHECKING = 'checking'          # reading a program without moving
    RUNNING = 'running'            # running a program


class ProblemKind(str, Enum):
    ESTOP = 'estop'
    LIMIT = 'limit'
    OFF_TABLE = 'off_table'
    HOMING_FAILED = 'homing_failed'
    LINK_LOST = 'link_lost'
    PROGRAM_ERROR = 'program_error'
    REFUSED = 'refused'
    PROBE_NO_TOUCH = 'probe_no_touch'
    PROBE_TOUCHING = 'probe_touching'
    UNKNOWN = 'unknown'


class AxisKind(str, Enum):
    LINEAR = 'linear'  # inches
    ROTARY = 'rotary'  # degrees


class InputKind(str, Enum):
    LIMIT = 'limit'
    ESTOP = 'estop'
    PROBE = 'probe'
    OTHER = 'other'


class ProgramOutcome(str, Enum):
    RUNNING = 'running'
    FINISHED = 'finished'
    STOPPED = 'stopped'
    FAILED = 'failed'


class OverrideKind(str, Enum):
    FEED = 'feed'
    SPINDLE = 'spindle'


class MachineKind(str, Enum):
    """What is behind the contract. A fake or simulated machine never reports to
    the live site as the machine."""
    REAL = 'real'
    SIMULATED = 'simulated'
    FAKE = 'fake'


class Action(str, Enum):
    """Every action of ``Machine``. ``MachineStatus.actions`` has one entry for each."""
    STOP = 'stop'
    PAUSE = 'pause'
    RESUME = 'resume'
    UNLOCK = 'unlock'
    HOME = 'home'
    JOG = 'jog'
    JOG_CANCEL = 'jog_cancel'
    SET_WORK_ZERO = 'set_work_zero'
    SET_WORK_ZERO_AT = 'set_work_zero_at'
    PROBE_Z_ZERO = 'probe_z_zero'
    RAISE_Z = 'raise_z'
    GO_TO = 'go_to'
    SPINDLE_ON = 'spindle_on'
    SPINDLE_OFF = 'spindle_off'
    SET_OVERRIDE = 'set_override'
    CHECK_PROGRAM = 'check_program'
    RUN_PROGRAM = 'run_program'
    # The board passage
    READ_SETTINGS = 'read_settings'
    SAVE_SETTINGS = 'save_settings'
    SEND_RAW = 'send_raw'


# --- The status ---

class _Shape(BaseModel):
    """Base for everything in the status. Snapshots are never changed in place."""
    model_config = ConfigDict(frozen=True)


class Axis(_Shape):
    name: str = Field(description='Axis letter, lower case: "x", "y", "z", "a".')
    kind: AxisKind = Field(description='Linear (inches) or rotary (degrees).')


class Problem(_Shape):
    """Something is wrong. Lasts as long as an alarm or a disconnection does; in
    ``ready``, until the next action is accepted."""
    kind: ProblemKind = Field(description='Which kind of problem, from the fixed list.')
    sentence: str = Field(description='A plain sentence for the student.')
    raw: Optional[str] = Field(
        default=None, description='What the board said, untranslated, for the log.')
    line: Optional[int] = Field(
        default=None, description='For program_error: the line refused, counted from 1.')
    line_text: Optional[str] = Field(
        default=None, description='For program_error: the text of that line.')


class MachineInput(_Shape):
    name: str = Field(description='The name shown: "X/Z limit", "Y limit", "E-stop", "Probe".')
    kind: InputKind = Field(description='What the input is for.')
    active: bool = Field(description='Is it pressed (or triggered) now.')


class Spindle(_Shape):
    on: bool = Field(description='Is the spindle turning.')
    rpm: float = Field(description='The speed asked for, in RPM. 0 when off.')


class Overrides(_Shape):
    feed: int = Field(description='Feed override, percent. 100 is as programmed.')
    spindle: int = Field(description='Spindle speed override, percent.')


class ProgramProgress(_Shape):
    """The program being run, or the last one. Kept until the next one starts."""
    name: str = Field(description='The name the program was given.')
    total_lines: int = Field(description='Lines in the program, blank ones included.')
    line_reached: int = Field(
        description='The line the machine is carrying out (not the last line handed '
                    'to it), counted from 1. 0 before the first.')
    line_approximate: bool = Field(
        default=False,
        description='True where the machine cannot say exactly which line it is on.')
    is_check: bool = Field(description='True for a check: read through, nothing moves.')
    started_at: datetime = Field(description='When it started.')
    outcome: ProgramOutcome = Field(description='Running, or how it ended.')


class ActionAvailability(_Shape):
    allowed: bool = Field(description='May this action be asked for now.')
    reason: Optional[str] = Field(
        default=None, description='When not allowed, why, for the student: "Home first".')


class Capabilities(_Shape):
    """Facts about this machine that do not change while it runs."""
    can_home: bool = Field(description='Does it have working home switches.')
    homes_one_axis_at_a_time: bool = Field(
        description='True where axes share a switch input and must be homed singly.')
    has_probe: bool = Field(description='Is a probe wired.')
    has_overrides: bool = Field(description='Can feed and spindle be overridden.')
    can_check_program: bool = Field(description='Can it read a program without moving.')
    dialect: str = Field(description='The G-code dialect it accepts, e.g. "grblhal".')
    travel: Dict[str, Optional[float]] = Field(
        description='Travel per axis, in inches (degrees for a rotary axis); None '
                    'where not known or unlimited.')
    table: Dict[str, Optional[List[float]]] = Field(
        default_factory=dict,
        description='The edges of the table: per axis, the lowest and highest machine '
                    'position, in inches. None or absent where not known. They mean '
                    'something only on a machine that is homed.')
    spindle_range: List[float] = Field(description='Lowest and highest spindle RPM.')
    careful_speed: float = Field(
        description='The fastest jog allowed before the position is trusted, '
                    'inches a minute.')
    top_speed: Dict[str, float] = Field(
        description='Top speed per axis, inches (or degrees) a minute.')
    held_jog_step: float = Field(
        description='The longest single jog to ask for while a jog button is held, '
                    'in inches. Holding a button is a run of these, topped up.')


class BoardInfo(_Shape):
    """The board passage: text the GPRO half shows and passes on, and never
    interprets."""
    identity: str = Field(description='What the board calls itself.')
    kind: MachineKind = Field(description='Real, simulated or fake.')


class BoardSetting(_Shape):
    id: str = Field(description="The board's own id for the setting.")
    name: str = Field(description='What it is.')
    unit: Optional[str] = Field(default=None, description='Its unit, if it has one.')
    value: str = Field(description='Its value now, as text.')
    differs: bool = Field(
        default=False, description='True where it differs from the saved known-good set.')


class MachineStatus(_Shape):
    """One snapshot of the machine."""
    state: State = Field(description='One of the six states.')
    activity: Activity = Field(description='What it is doing within that state.')
    problem: Optional[Problem] = Field(
        default=None, description='Present when something is wrong.')
    axes: List[Axis] = Field(description='The axes this machine has, in order.')
    position: Dict[str, float] = Field(
        description='Work position per axis: what the student sees.')
    machine_position: Dict[str, float] = Field(
        description="Position from the machine's own home, per axis.")
    homed: bool = Field(description='Has it been homed.')
    position_trusted: bool = Field(
        description='Does the machine believe its position. False after an alarm or '
                    'a hard stop, even if it was homed.')
    work_zero_set: Dict[str, bool] = Field(
        description="Per axis: has work zero been set since the position was last lost.")
    inputs: List[MachineInput] = Field(description='The inputs this machine has.')
    spindle: Spindle
    feed: float = Field(description='Current speed of travel, inches a minute.')
    overrides: Optional[Overrides] = Field(
        default=None, description='Present when the machine has overrides.')
    program: Optional[ProgramProgress] = Field(
        default=None, description='The program being run, or the last one.')
    actions: Dict[str, ActionAvailability] = Field(
        default_factory=dict,
        description='For every action: allowed now, or the reason it is not.')
    capabilities: Capabilities
    board: BoardInfo
    as_of: datetime = Field(description='When this snapshot was true.')

    @property
    def knows_position(self) -> bool:
        """Do machine positions mean anything: homed, and not unsure of itself
        since. Until then they are measured from wherever it was switched on."""
        return self.homed and self.position_trusted

    def work_zero(self) -> Optional[Dict[str, float]]:
        """Where work zero is, per axis, as a machine position. None while the
        machine does not know where it is."""
        if not self.knows_position:
            return None
        return {name: round(self.machine_position[name] - self.position[name], 4)
                for name in self.machine_position}

    def input_named(self, name: str) -> Optional[MachineInput]:
        for machine_input in self.inputs:
            if machine_input.name.lower() == name.lower():
                return machine_input
        return None

    def input_active(self, kind: InputKind) -> bool:
        """Is any input of this kind active."""
        return any(i.active for i in self.inputs if i.kind == kind)

    def axis(self, name: str) -> Optional[Axis]:
        for axis in self.axes:
            if axis.name == name.lower():
                return axis
        return None


# The usual sentence for each kind of problem. An implementation may say something
# more exact (which line, which switch).
PROBLEM_SENTENCES = {
    ProblemKind.ESTOP: 'The E-stop is pressed',
    ProblemKind.LIMIT: 'A limit switch was hit. The machine no longer knows exactly '
                       'where it is',
    ProblemKind.OFF_TABLE: 'That move would go past the edge of the table',
    ProblemKind.HOMING_FAILED: 'Homing did not find the switch',
    ProblemKind.LINK_LOST: 'The connection to the control box dropped. The machine may '
                           'still be moving and the spindle may still be on. Use the '
                           'E-stop',
    ProblemKind.PROGRAM_ERROR: 'The machine refused a line of the program',
    ProblemKind.REFUSED: 'The machine refused that command',
    ProblemKind.PROBE_NO_TOUCH: 'The probe touched nothing. Nothing was set',
    ProblemKind.PROBE_TOUCHING: 'The probe is already touching something',
    ProblemKind.UNKNOWN: 'The machine reported something GPRO does not recognise',
}


def problem(kind: ProblemKind, sentence: Optional[str] = None, raw: Optional[str] = None,
            line: Optional[int] = None, line_text: Optional[str] = None) -> Problem:
    """A ``Problem`` of this kind, with the usual sentence unless one is given."""
    return Problem(kind=kind, sentence=sentence or PROBLEM_SENTENCES[kind], raw=raw,
                   line=line, line_text=line_text)


def probe_no_touch(distance: float, raw: str) -> Problem:
    """The probe went this far down, in inches, and touched nothing."""
    return problem(ProblemKind.PROBE_NO_TOUCH,
                   f'The probe touched nothing in {distance:.2f} inches. Nothing was set',
                   raw=raw)


# --- What goes in ---

class _Input(BaseModel):
    """Base for what an action is given. Unknown fields are rejected."""
    model_config = ConfigDict(extra='forbid', frozen=True)


class Program(_Input):
    name: str = Field(description='A name to show, e.g. the job or the file.')
    gcode: str = Field(description='The G-code text, one command a line.')
    dialect: str = Field(
        description='The dialect it was written for. A machine refuses any but its own.')
    faults: Optional[List[str]] = Field(
        default=None,
        description='What the checks before a cut found wrong with it, a sentence '
                    'each. The machine makes the checks itself when it is asked to '
                    'run the program: a caller leaves this out, and anything sent is '
                    'replaced. A program with a fault is not run.')


class HomeRequest(_Input):
    axis: Optional[str] = Field(
        default=None, description='One axis to home, or None for all.')


class JogRequest(_Input):
    axis: str = Field(description='The axis to move.')
    distance: float = Field(
        description='How far, signed: inches, or degrees for a rotary axis.')
    speed: float = Field(gt=0, description='Inches (or degrees) a minute.')


class WorkZeroRequest(_Input):
    axes: List[str] = Field(min_length=1, description='The axes that are at zero here.')


class WorkZeroAtRequest(_Input):
    position: Dict[str, float] = Field(
        min_length=1,
        description='The machine position that is zero, for each axis to set: inches, '
                    'or degrees for a rotary axis.')


class GoToRequest(_Input):
    x: float = Field(description='Machine position to go to in X, inches.')
    y: float = Field(description='Machine position to go to in Y, inches.')


class ProbeRequest(_Input):
    height: float = Field(
        ge=0, description='The height of what the probe touches, above the surface '
                          'that is to be zero, in inches.')
    max_travel: float = Field(
        gt=0, description='The furthest down to go looking for it, in inches.')


class SpindleRequest(_Input):
    rpm: float = Field(gt=0, description='Spindle speed, RPM.')


class OverrideRequest(_Input):
    kind: OverrideKind = Field(description='Feed or spindle.')
    percent: int = Field(description='Percent of the programmed value.')


class RawRequest(_Input):
    line: str = Field(description="One line in the board's own language.")


# --- Errors ---

class MachineError(Exception):
    """Base for every expected failure of a machine action."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class RefusedError(MachineError):
    """A rule said no. The message is the reason, as in ``status.actions``."""

    def __init__(self, action: 'Action', reason: str):
        super().__init__(reason)
        self.action = action
        self.reason = reason


class NotConnectedError(RefusedError):
    """Refused because there is no connection to the machine."""


# --- The interface ---

StatusListener = Callable[[MachineStatus], None]


class Machine(ABC):
    """A CNC machine. Every action is allowed or refused by ``machine/rules.py``,
    judged on the status alone; a refused action raises ``RefusedError``.

    An action returns as soon as the machine has accepted it, not when the motion
    is finished: what happens next is read from the status. ``stop`` is the
    exception and returns once the machine has stopped.

    Units going in: inches, inches a minute, degrees, RPM.
    """

    @abstractmethod
    def status(self) -> MachineStatus:
        """The current snapshot."""

    @abstractmethod
    def subscribe(self, listener: StatusListener) -> Callable[[], None]:
        """Call ``listener`` with each new status. Returns a function that ends it.

        Listeners are called at least five times a second while anything is
        moving, except while homing, when the machine may have nothing to say.
        """

    @abstractmethod
    def close(self) -> None:
        """Let go of the machine. It is not stopped."""

    # --- Actions ---

    @abstractmethod
    def stop(self) -> None:
        """Stop everything as gently as possible and turn the spindle off."""

    @abstractmethod
    def pause(self) -> None:
        """Hold a program or a plain move."""

    @abstractmethod
    def resume(self) -> None:
        """Carry on from a pause."""

    @abstractmethod
    def unlock(self) -> None:
        """Clear an alarm."""

    @abstractmethod
    def home(self, axis: Optional[str] = None) -> None:
        """Find the machine's home: every axis, or one."""

    @abstractmethod
    def jog(self, axis: str, distance: float, speed: float) -> None:
        """One move by a distance. Holding a button is a run of short jogs."""

    @abstractmethod
    def jog_cancel(self) -> None:
        """End a jog now."""

    @abstractmethod
    def set_work_zero(self, axes: List[str]) -> None:
        """Here is zero, for these axes."""

    @abstractmethod
    def raise_z(self) -> None:
        """Lift the tool to the top of its travel."""

    @abstractmethod
    def set_work_zero_at(self, position: Dict[str, float]) -> None:
        """Zero is at this machine position, for these axes, wherever the tool is
        now. Nothing moves."""

    @abstractmethod
    def go_to(self, x: float, y: float) -> None:
        """Lift the tool to the top of its travel, then go to this machine
        position. It stays at the top."""

    @abstractmethod
    def probe_z_zero(self, height: float, max_travel: float) -> None:
        """Feed down until the probe touches something ``height`` inches tall, and
        make the surface it stands on Z work zero; then lift clear of it. If
        nothing is touched within ``max_travel``, nothing is set."""

    @abstractmethod
    def spindle_on(self, rpm: float) -> None:
        """Start the spindle."""

    @abstractmethod
    def spindle_off(self) -> None:
        """Stop the spindle."""

    @abstractmethod
    def set_override(self, kind: OverrideKind, percent: int) -> None:
        """Speed up or slow down a running program."""

    @abstractmethod
    def check_program(self, program: Program) -> None:
        """Have the machine read the whole program, moving nothing."""

    @abstractmethod
    def run_program(self, program: Program) -> None:
        """Run the program."""

    # --- The board passage: text that is shown and passed on, never interpreted ---

    @abstractmethod
    def read_settings(self) -> List[BoardSetting]:
        """The board's settings, each marked where it differs from the known-good set."""

    @abstractmethod
    def save_settings(self) -> None:
        """Save the current settings as the known-good set."""

    @abstractmethod
    def send_raw(self, line: str) -> List[str]:
        """Send one line as it is; returns the lines that came back."""

    @abstractmethod
    def board_log(self) -> List[str]:
        """The recent traffic with the board, as text, for "Copy diagnostics"."""
