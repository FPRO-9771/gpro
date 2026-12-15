"""Whether the site has a newer agent than this one.

The site publishes the agent package under ``/agent/`` and says which version
it has. The agent asks now and then and tells the page, which says "update
the agent". **Nothing here updates anything:** a person runs the install line
again, with the machine idle.

A checkout of the repository has no version (``dev``) and is never out of date.
"""
import json
import logging
import threading
from typing import Callable, Optional
from urllib import request

from machine.server.agent import Agent

log = logging.getLogger(__name__)

VERSION_PATH = '/agent/version'
CHECK_SECONDS = 60 * 60.0
FETCH_TIMEOUT = 5.0

# The version the site has; raises OSError or ValueError when it cannot be had.
Fetch = Callable[[], str]


def http_fetch(site: str) -> Fetch:
    url = site.rstrip('/') + VERSION_PATH

    def fetch() -> str:
        with request.urlopen(url, timeout=FETCH_TIMEOUT) as response:
            return str(json.loads(response.read())['version'])

    return fetch


class UpdateCheck:

    def __init__(self, agent: Agent, fetch: Optional[Fetch] = None,
                 every: float = CHECK_SECONDS):
        self._agent = agent
        self._fetch = fetch or http_fetch(agent.settings.site)
        self._every = every
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def step(self) -> None:
        """Ask once. No answer changes nothing: the last one stands."""
        try:
            latest = self._fetch()
        except (OSError, ValueError, KeyError, TypeError) as problem:
            log.debug('Could not ask the site for its agent version: %s', problem)
            return
        if latest != self._agent.latest_version:
            self._agent.set_latest_version(latest)
            if self._agent.info().update_available:
                log.info('A newer machine agent is available: %s (this is %s)',
                         latest, self._agent.version)

    def start(self) -> 'UpdateCheck':
        if self._thread is None:
            self._thread = threading.Thread(target=self._keep, name='update-check',
                                            daemon=True)
            self._thread.start()
        return self

    def close(self) -> None:
        self._stop.set()

    def _keep(self) -> None:
        while not self._stop.is_set():
            self.step()
            self._stop.wait(self._every)
