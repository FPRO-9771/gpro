"""The agent as something the laptop keeps running: set up, stop, start, status.

    python -m machine.server setup     save its settings; start at login from now on
    python -m machine.server stop      stop it, to use the USB port for something else
    python -m machine.server start     run it again
    python -m machine.server status    is it running, and what is the machine doing

The install script calls ``setup``; the rest are for a person. How a system
keeps a program running is the platform's business (``platform/``).
"""
import json
from pathlib import Path
from typing import Callable, List, Optional
from urllib import error, request

from machine.contract import MachineStatus, State
from machine.server import settings as agent_settings
from machine.server.api import API, LISTEN_ON
from machine.server.platform import Platform, ServiceState
from machine.server.settings import AgentSettings

# What ``status`` ends with, for the install script to read
EXIT_RUNNING = 0
EXIT_NOT_RUNNING = 3
EXIT_BUSY = 4          # a program is running or paused: not the time to update

ASK_TIMEOUT = 3.0
BUSY_IN = (State.RUNNING, State.PAUSED)

Say = Callable[[str], None]


def setup(home: Platform, folder: Path, command: List[str], program_folder: Path,
          site: Optional[str] = None, name: Optional[str] = None,
          machine_key: Optional[str] = None, port: Optional[int] = None) -> AgentSettings:
    """Save this install's settings and have the computer keep the agent
    running. Run again, it keeps the id it has, and whatever was not given."""
    changes = {'site': site, 'name': name, 'machine_key': machine_key, 'port': port}
    settings = agent_settings.load_or_create(folder).model_copy(
        update={key: value for key, value in changes.items() if value})
    agent_settings.save(folder, settings)
    home.install_service(command, program_folder)
    return settings


def ask(settings: AgentSettings) -> Optional[MachineStatus]:
    """The machine's status from the agent running on this computer, asked the
    way a page asks. None if nothing answers."""
    call = request.Request(f'http://{LISTEN_ON}:{settings.port}{API}/status',
                           headers={'Origin': settings.site})
    try:
        with request.urlopen(call, timeout=ASK_TIMEOUT) as response:
            return MachineStatus.model_validate(json.loads(response.read())['data'])
    except (OSError, error.URLError, ValueError, KeyError):
        return None


def status(home: Platform, settings: AgentSettings, say: Say = print) -> int:
    """Say whether the agent is running and what the machine is doing."""
    state = home.service_state()
    machine = ask(settings)
    if machine is None:
        say({ServiceState.NOT_INSTALLED: 'The machine agent is not installed on this computer.',
             ServiceState.STOPPED: 'The machine agent is stopped. Start it with: '
                                   'python -m machine.server start',
             ServiceState.RUNNING: 'The machine agent is set to run, but is not answering '
                                   f'on port {settings.port}. Its log is in {home.log_dir()}',
             }[state])
        return EXIT_NOT_RUNNING
    how = 'started by hand' if state != ServiceState.RUNNING else 'kept running by this computer'
    say(f'The machine agent "{settings.name}" is running ({how}), for {settings.site}.')
    say(f'The machine is {machine.state.value}'
        + (f': {machine.problem.sentence}' if machine.problem else '.'))
    return EXIT_BUSY if machine.state in BUSY_IN else EXIT_RUNNING


def stop(home: Platform, settings: AgentSettings, say: Say = print) -> int:
    machine = ask(settings)
    if machine is not None and machine.state in BUSY_IN:
        say('A program is running on the machine. Stop it at the CNC screen first.')
        return EXIT_BUSY
    home.stop_service()
    say('The machine agent is stopped. The USB port is free.')
    return 0


def start(home: Platform, settings: AgentSettings, say: Say = print) -> int:
    home.start_service()
    say('The machine agent is starting.')
    return 0
