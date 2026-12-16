"""This machine's facts, as data: what the mapper cannot ask the board.

Which pin letter is which named input, which alarm and error numbers are which
kind of problem (with the sentence shown), which axes turn, the order to home in,
the careful speed, the spindle's range. What the board can say for itself (travel,
top speeds, whether homing is on) is read from its settings instead
(``board.facts_from``).

**First guesses.** Written from the wiring plan (``plans/machine-control/
00-hardware.md``) and grblHAL's own lists, before the board was driven. Bring-up
corrects this file more than any other.

Imports: the contract's words only.
"""
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from machine.contract import InputKind, ProblemKind


@dataclass(frozen=True)
class InputWiring:
    """One named input, and the pin letters the board reports for it."""
    name: str
    kind: InputKind
    pins: str


@dataclass(frozen=True)
class Meaning:
    """What one of the board's alarm or error numbers means."""
    kind: ProblemKind
    sentence: Optional[str] = None  # None: the contract's usual sentence for the kind
    position_lost: bool = False     # for an alarm: can the position still be believed


# An alarm number that is not in the table: locked, shown with the board's own
# words, and the position not believed.
UNKNOWN_ALARM = Meaning(ProblemKind.UNKNOWN, position_lost=True)
# An error number that is not in the table.
REFUSED = Meaning(ProblemKind.REFUSED)


@dataclass(frozen=True)
class Profile:
    name: str
    axes: str                       # the axis letters expected, until the board says
    rotary: str                     # those that turn: degrees, never converted
    inputs: Tuple[InputWiring, ...]
    has_probe: bool
    homing_order: Tuple[str, ...]   # the axes with a home switch, in the order to home
    homes_one_axis_at_a_time: bool
    alarms: Dict[int, Meaning]
    errors: Dict[int, Meaning]
    careful_speed: float            # inches a minute: jogs before the position is trusted
    spindle_range: Tuple[float, float]  # RPM the spindle itself can run at
    top_speed: Dict[str, float]     # inches (degrees) a minute, until the board's are read
    dialect: str = 'grblhal'
    # Probing: the first touch and the second, inches a minute; how far to lift
    # between them, and clear of the puck after, inches. GUESSES (09-bring-up.md)
    probe_speeds: Tuple[float, float] = (3.0, 1.0)
    probe_lifts: Tuple[float, float] = (0.08, 0.5)
    has_overrides: bool = True
    can_check_program: bool = True

    def alarm(self, code: Optional[int]) -> Meaning:
        return self.alarms.get(code, UNKNOWN_ALARM)

    def error(self, code: int) -> Meaning:
        return self.errors.get(code, REFUSED)

    def wired_inputs(self) -> Tuple[InputWiring, ...]:
        """The inputs to list, pressed or not. The probe only if one is wired."""
        return tuple(wiring for wiring in self.inputs
                     if wiring.kind != InputKind.PROBE or self.has_probe)


# The OMIO X8-2200L with the Expatria PicoBOB on the DAOKI breakout board.
OMIO_PICOBOB = Profile(
    name='OMIO X8-2200L, PicoBOB',
    axes='XYZA',
    rotary='A',
    inputs=(
        # X and Z share one input on this board: one press lights both letters.
        InputWiring('X/Z limit', InputKind.LIMIT, 'XZ'),
        InputWiring('Y limit', InputKind.LIMIT, 'Y'),
        InputWiring('E-stop', InputKind.ESTOP, 'E'),
        InputWiring('Probe', InputKind.PROBE, 'P'),
    ),
    has_probe=False,
    # Z first, so the tool is clear of the work before anything moves sideways.
    homing_order=('Z', 'X', 'Y'),
    homes_one_axis_at_a_time=True,
    alarms={
        1: Meaning(ProblemKind.LIMIT, position_lost=True),
        2: Meaning(ProblemKind.OFF_TABLE),
        3: Meaning(ProblemKind.UNKNOWN,
                   'The machine was reset while it was moving. It no longer knows '
                   'exactly where it is', position_lost=True),
        4: Meaning(ProblemKind.PROBE_TOUCHING),
        5: Meaning(ProblemKind.PROBE_NO_TOUCH),
        6: Meaning(ProblemKind.HOMING_FAILED, 'Homing was stopped before it finished',
                   position_lost=True),
        8: Meaning(ProblemKind.HOMING_FAILED, 'Homing could not back off the switch',
                   position_lost=True),
        9: Meaning(ProblemKind.HOMING_FAILED, position_lost=True),
        10: Meaning(ProblemKind.ESTOP, position_lost=True),
        11: Meaning(ProblemKind.UNKNOWN, 'The machine must be homed before it will move'),
        12: Meaning(ProblemKind.LIMIT, 'A limit switch is pressed. Unlock, then jog off it'),
        18: Meaning(ProblemKind.HOMING_FAILED, position_lost=True),
    },
    errors={
        15: Meaning(ProblemKind.OFF_TABLE),
    },
    careful_speed=30.0,
    # The Jingrui VFD's range. To confirm: the lowest it runs at, and what the
    # 0-10 V output gives at each end. The board's own maximum ($30) caps the top.
    spindle_range=(6000.0, 24000.0),
    # Guesses, used only until the board's settings ($110...) have been read.
    top_speed={'x': 100.0, 'y': 100.0, 'z': 50.0, 'a': 3600.0},
)
