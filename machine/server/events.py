"""Each new thing worth telling a page, handed to every open event stream.

A stream gets the latest of each kind of event and nothing older: a page that
is slow to read misses the statuses in between, never the newest one, and
never holds anything up. Whoever publishes (the machine's own thread) returns
at once.

Imports: the standard library only.
"""
import threading
from typing import Dict, List, Optional


class Mailbox:
    """One stream's events waiting to be sent: the latest of each kind."""

    def __init__(self):
        self._changed = threading.Condition()
        self._waiting: Dict[str, str] = {}
        self._closed = False

    def put(self, kind: str, text: str) -> None:
        with self._changed:
            self._waiting.pop(kind, None)   # so the newest kind is sent last
            self._waiting[kind] = text
            self._changed.notify_all()

    def close(self) -> None:
        with self._changed:
            self._closed = True
            self._changed.notify_all()

    def take(self, timeout: float) -> Optional[Dict[str, str]]:
        """What is waiting, by kind, after at most ``timeout`` seconds: empty if
        nothing came. None once the mailbox is closed."""
        with self._changed:
            if not self._waiting and not self._closed:
                self._changed.wait(timeout)
            if self._closed:
                return None
            waiting, self._waiting = self._waiting, {}
            return waiting


class Hub:
    """Every open stream's mailbox. Remembers the latest of each kind, so a new
    stream starts with the present."""

    def __init__(self):
        self._lock = threading.Lock()
        self._latest: Dict[str, str] = {}
        self._mailboxes: List[Mailbox] = []
        self._closed = False

    def publish(self, kind: str, text: str) -> None:
        with self._lock:
            self._latest[kind] = text
            mailboxes = list(self._mailboxes)
        for mailbox in mailboxes:
            mailbox.put(kind, text)

    def open(self) -> Mailbox:
        mailbox = Mailbox()
        with self._lock:
            for kind, text in self._latest.items():
                mailbox.put(kind, text)
            if self._closed:
                mailbox.close()
            self._mailboxes.append(mailbox)
        return mailbox

    def leave(self, mailbox: Mailbox) -> None:
        with self._lock:
            if mailbox in self._mailboxes:
                self._mailboxes.remove(mailbox)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            mailboxes = list(self._mailboxes)
        for mailbox in mailboxes:
            mailbox.close()

    @property
    def streams(self) -> int:
        return len(self._mailboxes)
