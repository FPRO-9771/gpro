"""Failures in talking to the board: the port, the link, and what grblHAL answers.

The mapper turns these into the contract's errors. Nothing above the contract sees them.
"""
from typing import Optional


class MachineError(Exception):
    """Base for every expected failure talking to the board."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class TransportError(MachineError):
    """The port could not be opened, or the connection dropped."""


class NotConnectedError(MachineError):
    """An action was asked for with no connection to the board."""

    def __init__(self, message: str = 'Not connected to the machine'):
        super().__init__(message)


class NoReplyError(MachineError):
    """The board did not answer in time."""


class CommandError(MachineError):
    """The board answered a line with ``error:N``."""

    def __init__(self, line: str, code: int, text: Optional[str] = None):
        detail = f': {text}' if text else ''
        super().__init__(f"The machine refused '{line}' (error {code}{detail})")
        self.line = line
        self.code = code
        self.text = text


class AlarmError(MachineError):
    """The board raised an alarm (or was reset) while a line was waiting for its reply."""

    def __init__(self, line: str, code: Optional[int], text: Optional[str] = None):
        what = 'was reset' if code is None else f'raised alarm {code}'
        detail = f': {text}' if text else ''
        super().__init__(f"The machine {what} during '{line}'{detail}")
        self.line = line
        self.code = code
        self.text = text


class AbandonedError(MachineError):
    """A line was given up on before the board answered it, or was never sent:
    Stop was pressed, or whoever was sending it no longer wants it sent."""

    def __init__(self, line: str, reason: str = 'given up'):
        super().__init__(f"'{line}' was not carried through: {reason}")
        self.line = line
