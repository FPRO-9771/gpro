"""What an install of the agent remembers, kept as one small file.

Made once, at install: the agent's id and name never change for that install.
The folder it lives in comes from the platform (``machine/server/platform``).
"""
import json
from pathlib import Path
from typing import Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field

FILE_NAME = 'agent.json'
DEFAULT_SITE = 'https://cnc.fpro.team'
DEFAULT_NAME = 'Shop laptop'
DEFAULT_PORT = 8765


class AgentSettings(BaseModel):
    model_config = ConfigDict(frozen=True)

    agent_id: str = Field(description='A random id, made once.')
    name: str = Field(default=DEFAULT_NAME, description='What this agent is called.')
    site: str = Field(
        default=DEFAULT_SITE,
        description='The address of the GPRO site: the only origin whose pages may '
                    'call the local API, and where status reports go.')
    machine_key: Optional[str] = Field(
        default=None, description='The key that lets this agent post status to the site.')
    port: int = Field(default=DEFAULT_PORT, description='The port the local API listens on.')


def new_settings(**values) -> AgentSettings:
    """Settings for a new install, with an id of its own."""
    return AgentSettings(agent_id=uuid.uuid4().hex, **values)


def load(folder: Path) -> Optional[AgentSettings]:
    """The settings saved in ``folder``, or None if there are none yet."""
    path = folder / FILE_NAME
    if not path.exists():
        return None
    return AgentSettings.model_validate(json.loads(path.read_text()))


def save(folder: Path, settings: AgentSettings) -> None:
    """Save them, readable by this user only: the file holds the machine key."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / FILE_NAME
    path.touch(mode=0o600, exist_ok=True)
    path.chmod(0o600)
    path.write_text(json.dumps(settings.model_dump(), indent=2) + '\n')


def load_or_create(folder: Path) -> AgentSettings:
    """The saved settings; the first time, new ones, saved."""
    settings = load(folder)
    if settings is None:
        settings = new_settings()
        save(folder, settings)
    return settings
