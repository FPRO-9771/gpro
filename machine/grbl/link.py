"""The conversation with the board: lines out, replies in, on one connection.

- A reader thread parses everything the board sends and hands each record on.
- ``send`` writes one line and waits for its ``ok`` or ``error:N``; one line is in
  flight at a time.
- Real-time bytes (``?``, ``!``, reset…) skip that queue and can be sent from any
  thread at any time, which is what lets Stop work while a line is waiting.
- A poll thread asks for status several times a second.
- Every byte in and out can be written to a traffic log, so a session with the
  real board can be turned into tests.

It does not know what any command is for.
"""
from datetime import datetime
import threading
from typing import Callable, List, Optional, TextIO

from machine.grbl import protocol
from machine.grbl.errors import (
    AbandonedError, AlarmError, CommandError, NoReplyError, NotConnectedError, TransportError,
)
from machine.grbl.protocol import Alarm, Error, Ok, Record, StatusReport, Welcome
from machine.grbl.transport import Transport

POLL_SECONDS = 0.2
READ_SECONDS = 0.05


class _Pending:
    """The line that is waiting for its reply."""

    def __init__(self, line: str):
        self.line = line
        self.replies: List[Record] = []
        self.done = threading.Event()
        self.failure: Optional[Exception] = None


class Link:
    def __init__(self, transport: Transport, on_record: Callable[[Record], None],
                 on_lost: Optional[Callable[[str], None]] = None,
                 traffic_log: Optional[TextIO] = None,
                 poll_seconds: Optional[float] = POLL_SECONDS,
                 on_traffic: Optional[Callable[[str, str], None]] = None):
        """``poll_seconds=None``: never ask for status unprompted (the kit asks
        itself). ``on_traffic(direction, text)`` hears every line both ways
        ('>' out, '<' in, '!' trouble, '#' a note), status reports included."""
        self.transport = transport
        self._on_record = on_record
        self._on_lost = on_lost
        self._log = traffic_log
        self._poll_seconds = poll_seconds
        self._on_traffic = on_traffic
        self._send_lock = threading.Lock()      # one line in flight
        self._write_lock = threading.Lock()     # bytes are not interleaved
        self._pending: Optional[_Pending] = None
        self._pending_lock = threading.Lock()
        self._welcome = threading.Event()
        self._stopping = threading.Event()
        self._threads: List[threading.Thread] = []
        self._last_status = ''
        self.connected = False

    # --- Life cycle ---

    def start(self) -> None:
        self.transport.open()
        self.connected = True
        self._stopping.clear()
        self._threads = [threading.Thread(target=self._read_loop, name='machine-reader', daemon=True)]
        if self._poll_seconds:
            self._threads.append(
                threading.Thread(target=self._poll_loop, name='machine-poll', daemon=True))
        for thread in self._threads:
            thread.start()

    def stop(self) -> None:
        self._stopping.set()
        self.connected = False
        for thread in self._threads:
            if thread is not threading.current_thread():
                thread.join(timeout=1.0)
        self._threads = []
        self.transport.close()
        self._fail_pending(NotConnectedError('Disconnected'))

    # --- Sending ---

    def send(self, line: str, timeout: Optional[float] = 5.0,
             allowed: Optional[Callable[[], bool]] = None) -> List[Record]:
        """Send one line; return what the board said before its ``ok``.

        Raises CommandError on ``error:N``, AlarmError if the board alarms or
        resets first, NoReplyError if nothing comes back in time.

        - ``timeout=None`` waits as long as it takes: a board holds back its
          ``ok`` while its planner is full, during a dwell, and while held.
          ``abandon`` is what ends such a wait.
        - ``allowed`` is asked at the last moment, with the port held, and the
          line is not sent (AbandonedError) if it says no. A real-time byte sent
          by a thread that first made ``allowed`` false therefore goes out
          either before the line or instead of it, never just ahead of it.
        """
        with self._send_lock:
            if not self.connected:
                raise NotConnectedError()
            pending = _Pending(line)
            with self._pending_lock:
                self._pending = pending
            try:
                self._write(line.encode('ascii') + b'\n', shown=line, allowed=allowed)
                if not pending.done.wait(timeout):
                    raise NoReplyError(f"No reply to '{line}' after {timeout:g} seconds")
            finally:
                with self._pending_lock:
                    self._pending = None
            if pending.failure:
                raise pending.failure
            return pending.replies

    def write(self, line: str) -> None:
        """Send one line without waiting for its reply. For the kit, which watches
        the traffic itself; anything that needs the answer uses ``send``."""
        if not self.connected:
            raise NotConnectedError()
        self._write(line.encode('ascii', 'replace') + b'\n', shown=line)

    def realtime(self, byte: bytes) -> None:
        """Send a real-time byte now, ahead of any line."""
        if not self.connected:
            raise NotConnectedError()
        printable = 0x20 < byte[0] < 0x7F
        self._write(byte, shown=byte.decode('ascii') if printable else f'<0x{byte[0]:02X}>')

    def note(self, text: str) -> None:
        """Put a remark in the traffic log: "pressing X limit now"."""
        self._trace('#', text)

    def reset(self, timeout: float = 3.0) -> None:
        """Soft reset, then wait for the welcome line."""
        self._welcome.clear()
        self.realtime(protocol.SOFT_RESET)
        if not self._welcome.wait(timeout):
            raise NoReplyError('No welcome line after a reset. Is this a grblHAL controller?')

    def abandon(self, reason: str = 'given up') -> None:
        """Give up on the line that is waiting for its reply, if there is one:
        ``send`` raises AbandonedError. For after a stop, when the board has
        thrown away what it had not yet read and the reply will never come."""
        self._fail_pending_line(lambda line: AbandonedError(line, reason))

    def _write(self, data: bytes, shown: str,
               allowed: Optional[Callable[[], bool]] = None) -> None:
        try:
            with self._write_lock:
                if allowed is not None and not allowed():
                    raise AbandonedError(shown, 'no longer wanted')
                self.transport.write(data)
        except TransportError as e:
            self._lost(e.message)
            raise
        self._trace('>', shown)

    # --- Receiving ---

    def _read_loop(self) -> None:
        buffer = b''
        while not self._stopping.is_set():
            try:
                data = self.transport.read(READ_SECONDS)
            except TransportError as e:
                if not self._stopping.is_set():
                    self._lost(e.message)
                return
            if not data:
                continue
            buffer += data
            *lines, buffer = buffer.split(b'\n')
            for raw in lines:
                text = raw.decode('ascii', 'replace').strip()
                record = protocol.parse_line(text)
                if record is not None:
                    self._received(text, record)

    def _received(self, text: str, record: Record) -> None:
        self._trace('<', text)

        try:
            self._on_record(record)
        except Exception as e:                  # a listener must never kill the reader
            self._trace('!', f'listener failed: {e!r}')

        if isinstance(record, Welcome):
            self._welcome.set()
            self._fail_pending_line(lambda line: AlarmError(line, None))
            return
        with self._pending_lock:
            pending = self._pending
            if pending is None or pending.done.is_set() or isinstance(record, StatusReport):
                return
            if isinstance(record, Ok):
                pending.done.set()
            elif isinstance(record, Error):
                pending.failure = CommandError(pending.line, record.code)
                pending.done.set()
            elif isinstance(record, Alarm):
                pending.failure = AlarmError(pending.line, record.code)
                pending.done.set()
            else:
                pending.replies.append(record)

    def _poll_loop(self) -> None:
        while not self._stopping.wait(self._poll_seconds):
            try:
                self.realtime(protocol.STATUS_QUERY)
            except (TransportError, NotConnectedError):
                return

    # --- Failure ---

    def _lost(self, reason: str) -> None:
        if not self.connected:
            return
        self.connected = False
        self._stopping.set()
        self._trace('!', reason)
        self._fail_pending(TransportError(reason))
        if self._on_lost:
            self._on_lost(reason)

    def _fail_pending(self, failure: Exception) -> None:
        self._fail_pending_line(lambda line: failure)

    def _fail_pending_line(self, make: Callable[[str], Exception]) -> None:
        with self._pending_lock:
            pending = self._pending
            if pending is not None and not pending.done.is_set():
                pending.failure = make(pending.line)
                pending.done.set()

    def _trace(self, direction: str, text: str) -> None:
        if self._on_traffic is not None:
            try:
                self._on_traffic(direction, text)
            except Exception:                   # a listener must never kill the reader
                pass
        if self._log is None:
            return
        # In the file, a status request and an unchanged status report are left out
        if direction == '>' and text == '?':
            return
        if direction == '<' and text.startswith('<'):
            if text == self._last_status:
                return
            self._last_status = text
        try:
            self._log.write(f"{datetime.now().strftime('%H:%M:%S.%f')[:-3]} {direction} {text}\n")
            self._log.flush()
        except (OSError, ValueError):
            pass
