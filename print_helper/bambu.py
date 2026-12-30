"""One Bambu Lab A1 on the local network, in Developer Mode.

Bambu doesn't document any of this for the A1. It was worked out against a real one, firmware
01.09, on 29 December 2026: files go by FTP over TLS, and starting and status by MQTT over TLS.
"""
import ftplib
import hashlib
import json
import logging
import re
import socket
import ssl
import subprocess
import threading
import time
from typing import Callable, Dict, Optional

from print_helper import words

FILES, MESSAGES = 990, 8883
USER = 'bblp'
PLATE = 'Metadata/plate_1.gcode'
BUSY = ('PREPARE', 'SLICING', 'RUNNING')
FREE = {'IDLE': None, 'FINISH': 'done', 'FAILED': 'failed'}
START_WITHIN = 90
ANSWER_WITHIN = 15
_NAME = re.compile(r'gpro-([0-9a-f-]{36})\.gcode\.3mf')

log = logging.getLogger('print_helper')


class CouldNotSend(Exception):
    """The print has certainly not started. Says why, for the person who sent it."""


class WrongPrinter(OSError):
    """What is at the address isn't the printer it should be."""


class MayHaveStarted(Exception):
    """The start was sent, and then nothing sure was heard. A person has to look."""


def _tls() -> ssl.SSLContext:
    # The printer signs its own certificate; Bambu gives no way to check it. See Printer.certificate
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


class Files(ftplib.FTP_TLS):
    """FTP that is TLS from the first byte, with the same TLS session for the data."""

    def __init__(self, address: str, code: str, timeout: float = 60):
        super().__init__(context=_tls(), timeout=timeout)
        self.host, self.port = address, FILES
        plain = socket.create_connection((address, FILES), 10)
        plain.settimeout(timeout)
        self.sock = self.context.wrap_socket(plain)
        self.af = self.sock.family
        self.file = self.sock.makefile('r', encoding=self.encoding)
        self.welcome = self.getresp()
        for command in (f'USER {USER}', f'PASS {code}', 'PBSZ 0', 'PROT P'):
            self.sendcmd(command)

    def ntransfercmd(self, cmd, rest=None):
        connection, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        return self.context.wrap_socket(connection, session=self.sock.session), size

    def put(self, name: str, content: bytes) -> None:
        self.voidcmd('TYPE I')
        connection = self.transfercmd(f'STOR {name}')
        connection.sendall(content)
        connection.close()      # storbinary waits for a TLS goodbye the printer never answers
        self.voidresp()


def merge(old, new):
    """The A1 sends only what changed, so lay it over what is known. Lists go by their ids."""
    if isinstance(old, dict) and isinstance(new, dict):
        return {**old, **{key: merge(old.get(key), value) for key, value in new.items()}}
    if isinstance(old, list) and isinstance(new, list) and old and new and all(
            isinstance(item, dict) and 'id' in item for item in old + new):
        # A slot named with nothing but its id has been emptied
        by_id = {item['id']: item for item in old}
        for item in new:
            by_id[item['id']] = item if set(item) <= {'id', 'state'} else merge(by_id.get(item['id']), item)
        return list(by_id.values())
    return new


def _between(value, most: int) -> Optional[int]:
    """A number as GPRO will take it: whole, and from 0 to ``most``."""
    return max(0, min(most, int(value))) if isinstance(value, (int, float)) else None


class Printer:
    """Stays connected to one printer, and knows what it is doing."""

    def __init__(self, details: Dict, known: Dict[str, str], remember: Callable[[], None]):
        """``known`` is each printer's certificate, by serial number; ``remember`` saves it."""
        self.details, self.known, self.remember = details, known, remember
        self.id = details['id']
        self.serial: Optional[str] = None
        self.client = None
        self.online = False
        self.why_not: Optional[str] = None
        self.wrong_details = False      # whether it is Settings that has to be put right
        self.state: Dict = {}
        self.print_id: Optional[str] = None
        self.answer: Optional[Dict] = None
        self.sending = False
        self.changed = threading.Condition(threading.RLock())
        self.heard = 0      # how many times it has said what it is doing
        self.tried_at = -1e9
        self.connecting = self.closed = False

    # --- Staying connected ---

    def certificate(self) -> str:
        """
        Make sure this is the printer it was before, before giving it the access code.

        Returns:
            Its serial number, which its certificate names
        """
        pem = ssl.get_server_certificate((self.details['ip_address'], MESSAGES), timeout=5)
        subject = subprocess.run(['openssl', 'x509', '-noout', '-subject'], input=pem, timeout=10,
                                 capture_output=True, text=True).stdout
        found = re.search(r'CN\s*=\s*([^,/\s]+)', subject)
        serial = found.group(1) if found else ''
        wanted = self.details.get('serial_number')
        if not serial:
            raise WrongPrinter("What is at this address doesn't say it is a Bambu printer. Check the IP address.")
        if wanted and serial != wanted:
            raise WrongPrinter(f'The printer there has the serial number {serial}, and GPRO has {wanted}. If it '
                               'is the right printer, correct the serial number. If not, correct the IP address.')
        mark = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
        if self.known.setdefault(serial, mark) != mark:
            raise WrongPrinter("The printer doesn't prove it is the same one as before. Tell a mentor.")
        self.remember()
        return serial

    def connect(self) -> None:
        """Connect if it isn't, at most every 15 seconds, without waiting for it. Keeps itself
        connected after that."""
        if not self.client and not self.connecting and time.monotonic() - self.tried_at >= 15:
            self.connecting, self.tried_at = True, time.monotonic()
            threading.Thread(target=self._connect, daemon=True).start()

    def _connect(self) -> None:
        import paho.mqtt.client as mqtt
        try:
            self.serial = self.certificate()
            client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
            client.username_pw_set(USER, self.details['access_code'])
            client.tls_set_context(_tls())
            client.on_connect, client.on_disconnect = self._connected, self._disconnected
            client.on_message = lambda _client, _data, message: self.hear(message.payload)
            self.client = client
            client.connect(self.details['ip_address'], MESSAGES, keepalive=15)
            client.loop_start()
        except (OSError, subprocess.SubprocessError) as error:
            self.client = None
            self.why_not = (str(error) if isinstance(error, WrongPrinter)
                            else 'It is not answering. Is it on, and on the same network?')
            self.wrong_details = isinstance(error, WrongPrinter)
            log.info('Printer %s: %s (%s)', self.id, self.why_not, type(error).__name__)
        finally:
            self.connecting = False
            if self.closed:
                self.close()

    def close(self) -> None:
        self.closed = True
        client, self.client, self.online = self.client, None, False
        if client:
            client.disconnect()
            client.loop_stop()

    def _connected(self, client, _data, _flags, reason, _properties) -> None:
        if reason.is_failure:
            self.why_not, self.wrong_details = 'It refused the access code.', True
            return
        client.subscribe(f'device/{self.serial}/report')
        log.info('Printer %s: connected', self.id)
        self._ask_status()

    def _ask_status(self) -> None:
        self.ask({'pushing': {'sequence_id': '0', 'command': 'pushall'}})

    def _disconnected(self, *_) -> None:
        with self.changed:
            self.online, self.state = False, {}
            self.why_not = self.why_not or 'It stopped answering.'
            self.changed.notify_all()

    def ask(self, message: Dict) -> None:
        # Never asked for twice: a start that is repeated is a second print
        if not self.client:
            raise CouldNotSend('The printer stopped answering.')
        sent = self.client.publish(f'device/{self.serial}/request', json.dumps(message), qos=0)
        if sent.rc:
            raise CouldNotSend('The printer stopped answering.')

    def hear(self, payload: bytes) -> None:
        """Take in a message from the printer. One that makes no sense is let go."""
        try:
            said = json.loads(payload).get('print')
            if isinstance(said, dict):
                self._take_in(said)
        except Exception:
            log.exception('Printer %s said something odd', self.id)

    def _take_in(self, said: Dict) -> None:
        with self.changed:
            if said.get('command') == 'project_file':
                self.answer = said
            else:
                self.state = merge(self.state, said)
                self.online = 'gcode_state' in self.state
                if self.online:
                    self.why_not, self.wrong_details = None, False
                if 'gcode_state' in said:
                    self.heard += 1
                if self._named() and self.state.get('gcode_state') in (*BUSY, 'PAUSE'):
                    self.print_id = self._named()
            self.changed.notify_all()

    # --- What it is doing ---

    def _named(self) -> Optional[str]:
        """The id of GPRO's print it has. None for one started some other way."""
        named = _NAME.search(self.state.get('gcode_file') or '')
        return named and named.group(1)

    def status(self) -> Dict:
        """What to tell GPRO."""
        with self.changed:
            doing = self.state.get('gcode_state')
            if not self.online or doing not in (*BUSY, *FREE, 'PAUSE'):
                return {'printer_id': self.id, 'state': 'offline', 'problem': self.why_not or 'Connecting.',
                        'wrong_details': self.wrong_details}
            said = {'printer_id': self.id, 'spools': words.spools(self.state), **words.problem(self.state)}
            if doing in FREE:
                ours = (self._named() or self.print_id) if FREE[doing] else None
                # It forgets the file once a print has ended, but not the name it was given
                name = (self.state.get('subtask_name') or '')[:200] or None
                return {**said, 'state': 'free', 'print_id': ours, 'ended': FREE[doing],
                        'part_name': name if FREE[doing] else None}
            return {**said, 'state': 'paused' if doing == 'PAUSE' else 'printing',
                    'print_id': self._named(), 'step': words.step(self.state),
                    'percent': _between(self.state.get('mc_percent'), 100),
                    'minutes_left': _between(self.state.get('mc_remaining_time'), 100_000),
                    'stage': words.stage(self.state),
                    'layer': _between(self.state.get('layer_num'), 100_000),
                    'layers': _between(self.state.get('total_layer_num'), 100_000)}

    # --- Printing ---

    def print(self, print_id: str, part_name: str, spool: int, content: bytes, before: float) -> None:
        """
        Send a print file and start it, once.

        Args:
            before: The clock time after which it must not start: the bed may not be clear. A
                clock time, as this Mac may sleep in the middle, and other timers stop then

        Raises:
            CouldNotSend: It has not started
            MayHaveStarted: It might have
        """
        self._check_free(before)
        name = f'gpro-{print_id}.gcode.3mf'
        try:
            files = Files(self.details['ip_address'], self.details['access_code'])
            try:
                for old in files.nlst():
                    if _NAME.fullmatch(old.rsplit('/', 1)[-1]):
                        files.delete(old)
                files.put(name, content)
                if files.size(name) != len(content):
                    raise CouldNotSend('Only part of the file reached the printer. Send it again.')
            finally:
                files.close()
        except (OSError, EOFError, ftplib.Error) as error:
            log.warning('Sending the file failed: %s', type(error).__name__)
            raise CouldNotSend("The file didn't reach the printer. Check it has its memory card, and "
                               'send it again.') from error

        with self.changed:
            self._check_free(before)
            self.answer = None
            outside = spool == words.OUTSIDE_SPOOL
            self.ask({'print': {
                'command': 'project_file', 'sequence_id': '1', 'param': PLATE,
                'url': f'file:///sdcard/{name}', 'file': name, 'md5': '', 'subtask_name': part_name,
                'project_id': '0', 'profile_id': '0', 'task_id': '0', 'subtask_id': '0',
                'bed_type': 'auto', 'bed_levelling': True, 'flow_cali': False, 'vibration_cali': False,
                'layer_inspect': False, 'timelapse': False,
                'use_ams': not outside, 'ams_mapping': [] if outside else [spool]}})
            until = time.monotonic() + START_WITHIN
            while self.print_id != print_id:
                if self.answer and str(self.answer.get('result', '')).lower() == 'fail':
                    raise CouldNotSend(f'The printer refused it: {self.answer.get("reason") or "no reason given"}.')
                if not self.changed.wait(until - time.monotonic()) and time.monotonic() >= until:
                    raise MayHaveStarted('The printer never said it had started. Go and look at it.')

    def _check_free(self, before: float) -> None:
        """Ask the printer, rather than trust what it said last: that may be from before a sleep."""
        with self.changed:
            heard = self.heard
            self._ask_status()
            if not self.changed.wait_for(lambda: self.heard > heard, ANSWER_WITHIN):
                raise CouldNotSend('The printer is not answering.')
            if self.status()['state'] != 'free':
                raise CouldNotSend('The printer is busy.')
        if time.time() > before:
            raise CouldNotSend('Sending it took too long, so it was not started. Check the bed is still '
                               'empty, then send it again.')
