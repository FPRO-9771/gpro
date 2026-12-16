"""What the site has not been told yet: kept on this laptop until it has.

For records that must not be lost when the internet is down: each zero that is
set and, with unit 08, each cut. (A status report is not one of these: the next
says everything again.) In order, in one small file, so they outlive the agent.

Every op sent from here is safe to receive twice. A record is for the site it
was made for, and only a machine that may report to that site makes one
(``may_report``): what a pretend machine did never reaches the live site, even
if the agent is later pointed at it.
"""
import json
import logging
import os
from pathlib import Path
import threading
from typing import Any, Callable, Dict, List, Optional
from urllib import error
from urllib.parse import urlsplit

from machine.contract import MachineKind

log = logging.getLogger(__name__)

FILE_NAME = 'outbox.json'
MOST_KEPT = 1000        # the oldest go first; years of zeros, or a site that never takes them
LOCAL_HOSTS = ('localhost', '127.0.0.1')

# The site has looked at the record and will never take it
REFUSED = (400, 409, 422)
# This one is not for now (an op the site does not have yet); the others may be
NOT_FOUND = 404

# Sends one op to the site; raises OSError when it was not taken.
Call = Callable[[str, Dict[str, Any]], None]


def may_report(kind: MachineKind, site: str) -> bool:
    """Only a real machine reports to a site that is not on this computer."""
    return kind == MachineKind.REAL or urlsplit(site).hostname in LOCAL_HOSTS


def read_json(path: Optional[Path], otherwise: Any) -> Any:
    """What a small file of the agent's holds. A file that is missing is nothing
    new; one that cannot be read is said so, and never stops the agent."""
    if path is None or not path.exists():
        return otherwise
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError) as problem:
        log.error('%s could not be read and is started afresh: %s', path, problem)
        return otherwise


def write_json(path: Optional[Path], value: Any) -> None:
    """Replace the file whole, so that a crash leaves the old one or the new one."""
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix('.new')
        new.write_text(json.dumps(value, indent=1) + '\n')
        os.replace(new, path)
    except OSError as problem:
        log.error('%s could not be written: %s', path, problem)


class Outbox:

    def __init__(self, folder: Optional[Path] = None):
        """Without a folder it is kept in memory only."""
        self._path = folder / FILE_NAME if folder else None
        self._lock = threading.Lock()
        kept = read_json(self._path, [])
        self._waiting: List[Dict[str, Any]] = kept if isinstance(kept, list) else []

    def add(self, site: str, op: str, data: Dict[str, Any]) -> None:
        with self._lock:
            self._waiting.append({'site': site, 'op': op, 'data': data})
            dropped = len(self._waiting) - MOST_KEPT
            if dropped > 0:
                log.error('The site has not taken %d records; the oldest is dropped', MOST_KEPT)
                del self._waiting[:dropped]
            write_json(self._path, self._waiting)

    def waiting(self, site: str) -> List[Dict[str, Any]]:
        """What is still to be sent to this site, oldest first."""
        with self._lock:
            return [item for item in self._waiting if item['site'] == site]

    def send(self, site: str, call: Call) -> bool:
        """Send what is waiting, in order. False if some of it is waiting still."""
        for item in self.waiting(site):
            try:
                call(item['op'], item['data'])
            except error.HTTPError as problem:
                if problem.code == NOT_FOUND:
                    continue
                if problem.code not in REFUSED:
                    return False
                log.error('The site will not take a record (%s, %s): it is dropped: %s',
                          item['op'], problem.code, item['data'])
            except (OSError, ValueError):
                return False
            self._done(item)
        return not self.waiting(site)

    def _done(self, sent: Dict[str, Any]) -> None:
        with self._lock:
            self._waiting = [item for item in self._waiting if item is not sent]
            write_json(self._path, self._waiting)
