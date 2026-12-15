"""The laptop kept awake while a program runs.

A laptop that sleeps in the middle of a cut stops sending the program, and may
cut the power to the controller. So from the moment a program starts until it
has ended (a pause included) the platform is asked to stay awake.

This does not cover closing the lid, which sleeps a laptop whatever it was
asked: the screen says "keep the lid open" while cutting.

Imports: the contract.
"""
import logging
import threading
from typing import Callable, Optional

from machine.contract import Machine, MachineStatus, State

log = logging.getLogger(__name__)

# Asks to stay awake; what it returns lets go.
Hold = Callable[[], Callable[[], None]]

AWAKE_IN = (State.RUNNING, State.PAUSED)


class KeepAwake:

    def __init__(self, machine: Machine, hold: Hold):
        self._machine = machine
        self._hold = hold
        self._lock = threading.Lock()
        self._release: Optional[Callable[[], None]] = None
        self._unsubscribe: Optional[Callable[[], None]] = None

    @property
    def holding(self) -> bool:
        return self._release is not None

    def start(self) -> 'KeepAwake':
        if self._unsubscribe is None:
            self._unsubscribe = self._machine.subscribe(self._heard)
            self._heard(self._machine.status())
        return self

    def close(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._set(False)

    def _heard(self, status: MachineStatus) -> None:
        self._set(status.state in AWAKE_IN)

    def _set(self, awake: bool) -> None:
        with self._lock:
            if awake == self.holding:
                return
            try:
                if awake:
                    self._release = self._hold()
                else:
                    release, self._release = self._release, None
                    release()
            except OSError as problem:
                # Never a reason to hold the machine up
                log.warning('Could not %s: %s', 'keep this computer awake' if awake
                            else 'let this computer sleep again', problem)
