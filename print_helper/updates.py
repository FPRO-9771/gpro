"""Keeps an installed helper the same as the one GPRO has.

    <home>/versions/<version>/print_helper/   the programs: this one, and the one before
    <home>/current                            a link to the one to run
    <home>/previous                           a link to the one before

A version that starts but never manages to check in is given up on by run.sh, which goes back to
the one before and notes it in ``bad``.
"""
import hashlib
import io
import logging
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from print_helper.helper import GproError

RETRY_AFTER = 60        # Seconds, if GPRO doesn't answer
RESCUE_EVERY = 600

log = logging.getLogger('print_helper')
_FILE = re.compile(r'print_helper/\w+\.py')


class Updates:

    def __init__(self, home: Path):
        self.home = home
        self.version = (home / 'current').resolve().name
        self.said_working = False
        self.failed = None
        self.not_before = 0.0

    def working(self) -> None:
        """This version has checked in, so it is a good one."""
        if not self.said_working:
            (self.home / 'versions' / self.version / 'good').touch()
            self.said_working = True

    def _bad(self) -> set:
        try:
            return set((self.home / 'bad').read_text().split())
        except OSError:
            return set()

    def get(self, version: str, gpro) -> bool:
        """Get a version, if it isn't the one that is running. True if it is ready to start."""
        if version in (self.version, self.failed) or version in self._bad() or time.time() < self.not_before:
            return False
        try:
            self.install(gpro.program(), version)
        except GproError as error:
            log.warning('Could not get the new version: %s', error)
            self.not_before = time.time() + RETRY_AFTER
            return False
        except Exception:
            log.exception('Could not update')
            self.failed = version       # until it is started again
            return False
        for old in (self.home / 'versions').iterdir():
            if old.name not in (version, self.version):
                shutil.rmtree(old, ignore_errors=True)
        return True

    def rescue(self, gpro) -> bool:
        """Get whatever version GPRO has, when it won't take what this one says. True if there is
        another ready to start."""
        if time.time() < self.not_before:
            return False
        self.not_before = 0.0
        try:
            version = hashlib.sha256(gpro.program()).hexdigest()
        except GproError:
            version = self.version
        found = self.get(version, gpro)
        self.not_before = time.time() + RESCUE_EVERY
        return found

    def install(self, content: bytes, version: str) -> None:
        """Unpack a program, make sure it starts, and make it the current one."""
        if hashlib.sha256(content).hexdigest() != version:
            raise ValueError('The program did not arrive whole')
        folder = self.home / 'versions' / version
        shutil.rmtree(folder, ignore_errors=True)
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if not all(_FILE.fullmatch(name) for name in archive.namelist()):
                raise ValueError('There is something else in the program')
            archive.extractall(folder)
        subprocess.run([sys.executable, '-c', 'import print_helper.__main__'], check=True, timeout=60,
                       capture_output=True, cwd='/', env={
                           **os.environ, 'PYTHONPATH': f'{self.home / "lib"}:{folder}'})
        if (self.home / 'current').is_symlink():
            self._link('previous', (self.home / 'current').resolve().name)
        self._link('current', version)

    def _link(self, name: str, version: str) -> None:
        new = self.home / f'{name}.new'
        new.unlink(missing_ok=True)
        new.symlink_to(Path('versions') / version)
        os.replace(new, self.home / name)
