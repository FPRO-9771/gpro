"""macOS.

Kept running by a LaunchAgent of the signed-in user: no admin password, and
it starts when that person logs in, which is when a browser can reach it.
Kept awake by ``caffeinate``.
"""
import os
from pathlib import Path
import plistlib
import subprocess
import time
from typing import Callable, List

from machine.server.platform import Platform, PlatformError, ServiceState

FOLDER = 'GPRO Machine Agent'
LABEL = 'team.fpro.gpro-machine-agent'
# What launchd itself writes: only what the agent says before its own log is open.
LAUNCH_LOG = 'launchd.log'
# launchd will not start it again sooner than this after it dies.
RESTART_SECONDS = 5
# Told to end, the agent stops the machine first: how long launchd waits for that
# before it kills the agent outright.
END_SECONDS = 30
# Unloading takes a moment; loading again too soon is refused.
LOAD_TRIES = 10
LOAD_WAIT_SECONDS = 0.5


class MacOS(Platform):

    def __init__(self, home: Path = None, run=subprocess.run, popen=subprocess.Popen,
                 sleep=time.sleep):
        self._home = home or Path.home()
        self._run, self._popen, self._sleep = run, popen, sleep

    # --- Where things are kept ---

    def config_dir(self) -> Path:
        return self._home / 'Library' / 'Application Support' / FOLDER

    def log_dir(self) -> Path:
        return self._home / 'Library' / 'Logs' / FOLDER

    # --- Kept running ---

    @property
    def plist(self) -> Path:
        return self._home / 'Library' / 'LaunchAgents' / f'{LABEL}.plist'

    def install_service(self, command: List[str], folder: Path) -> None:
        self.log_dir().mkdir(parents=True, exist_ok=True)
        launch_log = str(self.log_dir() / LAUNCH_LOG)
        self._unload()
        self.plist.parent.mkdir(parents=True, exist_ok=True)
        self.plist.write_bytes(plistlib.dumps({
            'Label': LABEL,
            'ProgramArguments': [str(part) for part in command],
            'WorkingDirectory': str(folder),
            'RunAtLoad': True,
            'KeepAlive': True,
            'ThrottleInterval': RESTART_SECONDS,
            'ExitTimeOut': END_SECONDS,
            'ProcessType': 'Interactive',
            'StandardOutPath': launch_log,
            'StandardErrorPath': launch_log,
        }))
        self._load()

    def start_service(self) -> None:
        self._must_be_installed()
        if self.service_state() != ServiceState.RUNNING:
            self._load()

    def stop_service(self) -> None:
        self._must_be_installed()
        self._unload()

    def service_state(self) -> ServiceState:
        if not self.plist.exists():
            return ServiceState.NOT_INSTALLED
        loaded = self._launchctl('print', self._target()).returncode == 0
        return ServiceState.RUNNING if loaded else ServiceState.STOPPED

    def _must_be_installed(self) -> None:
        if not self.plist.exists():
            raise PlatformError('The machine agent has not been installed on this computer')

    def _domain(self) -> str:
        return f'gui/{os.getuid()}'

    def _target(self) -> str:
        return f'{self._domain()}/{LABEL}'

    def _launchctl(self, *words: str):
        return self._run(['launchctl', *words], capture_output=True, text=True)

    def _load(self) -> None:
        for _ in range(LOAD_TRIES):
            result = self._launchctl('bootstrap', self._domain(), str(self.plist))
            if result.returncode == 0:
                return
            self._sleep(LOAD_WAIT_SECONDS)
        raise PlatformError('macOS would not start the machine agent: '
                            + (result.stderr or result.stdout or '').strip())

    def _unload(self) -> None:
        """Not loaded is not an error."""
        self._launchctl('bootout', self._target())

    # --- Awake ---

    def keep_awake(self) -> Callable[[], None]:
        # -d the display, -i idle sleep, -m the disk, -s the system (on mains power);
        # -w: for no longer than this process lives
        holder = self._popen(['caffeinate', '-dims', '-w', str(os.getpid())])
        return holder.terminate

    # --- What to tell a person ---

    def install_line(self, site: str) -> str:
        return f"curl -fsSL {site.rstrip('/')}/agent/install.sh | sh"
