"""macOS."""
from pathlib import Path

from machine.server.platform import Platform

FOLDER = 'GPRO Machine Agent'


class MacOS(Platform):

    def config_dir(self) -> Path:
        return Path.home() / 'Library' / 'Application Support' / FOLDER

    def log_dir(self) -> Path:
        return Path.home() / 'Library' / 'Logs' / FOLDER
