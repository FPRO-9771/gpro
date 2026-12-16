"""The rig: the control surface for making a pretend machine misbehave.

Used by tests, and by a developer trying the screen. The fake machine
(``machine/fake.py``) and the simulated board (``machine/grbl/sim.py``) both
implement it, so the contract tests can make the same things happen to both.

It knows nothing of the contract and nothing of any board: input names and action
names are plain text. Imports: the standard library only.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Situation:
    """What kind of machine to start as."""
    can_home: bool = True
    has_probe: bool = False
    homed: bool = False          # start already homed, position trusted
    work_zero_set: bool = False  # start with work zero set on every axis
    moving: bool = False         # start already moving, as a board found mid-move


class Rig(ABC):

    @abstractmethod
    def press(self, input_name: str) -> None:
        """Press and hold an input: "E-stop", "X/Z limit", "Y limit", "Probe"."""

    @abstractmethod
    def release(self, input_name: str) -> None:
        """Let go of an input."""

    @abstractmethod
    def place_puck(self, top: Optional[float]) -> None:
        """Put the probe's puck under the bit, its top at this machine Z (inches):
        the probe touches whenever Z is there or lower. None takes it away."""

    @abstractmethod
    def drop_link(self) -> None:
        """Lose the connection to the board."""

    @abstractmethod
    def restore_link(self) -> None:
        """Bring the connection back."""

    @abstractmethod
    def fail_next(self, action: str, sentence: Optional[str] = None) -> None:
        """Make the next ``action`` fail after it has been accepted. For "home",
        the homing does not find its switch."""

    @abstractmethod
    def fail_program_at(self, line: int) -> None:
        """Make the machine refuse this line (counted from 1) of the next program."""

    @abstractmethod
    def advance(self, seconds: float) -> None:
        """Let this much of the machine's time pass. Under a test's clock it
        returns at once; otherwise it waits."""
