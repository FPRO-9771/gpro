"""Everything that differs by operating system, behind one interface.

Nothing outside this folder may know which system it is on: no system paths,
no system commands, no asking. There is one file per system; only macOS is
built so far.
"""
from abc import ABC, abstractmethod
from pathlib import Path
import sys


class Platform(ABC):

    @abstractmethod
    def config_dir(self) -> Path:
        """Where the agent keeps what it remembers: its id, its name, the machine key."""

    @abstractmethod
    def log_dir(self) -> Path:
        """Where the agent's logs go."""


def current() -> Platform:
    """The platform this agent is running on."""
    if sys.platform == 'darwin':
        from machine.server.platform.macos import MacOS
        return MacOS()
    raise NotImplementedError(
        f'The machine agent is built for macOS only so far, not {sys.platform}.')
