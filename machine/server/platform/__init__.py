"""Everything that differs by operating system, behind one interface.

Nothing outside this folder may know which system it is on: no system paths,
no system commands, no asking. There is one file per system, and one install
script and one uninstall script beside it; only macOS is built so far.
"""
from abc import ABC, abstractmethod
from enum import Enum
from pathlib import Path
import sys
from typing import Callable, List


class ServiceState(str, Enum):
    """The agent as something this computer keeps running."""
    NOT_INSTALLED = 'not installed'   # never set to start at login
    STOPPED = 'stopped'               # set up, and stopped by a person
    RUNNING = 'running'               # kept running: started at login, restarted after a crash


class PlatformError(Exception):
    """The system would not do what was asked. The message is for a person."""


class Platform(ABC):

    # --- Where things are kept ---

    @abstractmethod
    def config_dir(self) -> Path:
        """Where the agent keeps what it remembers: its id, its name, the machine key."""

    @abstractmethod
    def log_dir(self) -> Path:
        """Where the agent's logs go."""

    # --- Kept running ---

    @abstractmethod
    def install_service(self, command: List[str], folder: Path) -> None:
        """Have this computer run ``command`` in ``folder`` from now on: now, at
        every login, and again if it dies. Replaces an earlier set-up. (Taking
        it away again is the uninstall script's work.)"""

    @abstractmethod
    def start_service(self) -> None:
        """Run it again after ``stop_service``."""

    @abstractmethod
    def stop_service(self) -> None:
        """Stop it, and leave it stopped until ``start_service`` or the next login."""

    @abstractmethod
    def service_state(self) -> ServiceState:
        """Whether it is set up, and whether it is being kept running."""

    # --- Awake ---

    @abstractmethod
    def keep_awake(self) -> Callable[[], None]:
        """Keep this computer from sleeping by itself, until what is returned
        is called, or this process ends. Closing a laptop's lid still sleeps it."""

    # --- What to tell a person ---

    @abstractmethod
    def install_line(self, site: str) -> str:
        """The line a person pastes to install or update the agent from ``site``."""


def current() -> Platform:
    """The platform this agent is running on."""
    if sys.platform == 'darwin':
        from machine.server.platform.macos import MacOS
        return MacOS()
    raise NotImplementedError(
        f'The machine agent is built for macOS only so far, not {sys.platform}.')
