"""Checks in with GPRO every few seconds, and does what it says."""
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Dict, List, Optional
from urllib.parse import urlsplit

from print_helper.bambu import CouldNotSend, MayHaveStarted, Printer

EVERY = 3           # Seconds between check-ins
STUCK_AFTER = 180   # Seconds without finishing a turn before it gives up, to be started afresh

log = logging.getLogger('print_helper')


class GproError(Exception):
    """GPRO didn't answer, or said no."""


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """They could carry the key somewhere else."""

    def redirect_request(self, *_):
        return None


class Gpro:
    """GPRO's side of the conversation."""

    def __init__(self, url: str, key: str = ''):
        address = urlsplit(url)
        if address.scheme != 'https' and address.hostname not in ('localhost', '127.0.0.1'):
            raise ValueError('The address of GPRO has to start with https://')
        self.url, self.key = url.rstrip('/'), key
        self.opener = urllib.request.build_opener(_NoRedirects)

    def call(self, op: str, data: Dict, timeout: float = 15) -> bytes:
        request = urllib.request.Request(
            f'{self.url}/helper/ops/{op}', json.dumps(data).encode(),
            {'Content-Type': 'application/json', 'User-Agent': 'GPRO-Print-Helper',
             'Authorization': f'Bearer {self.key}'})
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            try:
                why = json.loads(error.read())['message']
            except (ValueError, KeyError, TypeError, OSError):
                why = f'it answered {error.code}'
            raise GproError(why) from error
        except (OSError, ValueError) as error:
            raise GproError(f'no answer ({type(error).__name__})') from error

    def check_in(self, **said) -> Dict:
        try:
            return json.loads(self.call('check_in_print_helper', said))['data']
        except (ValueError, KeyError) as error:
            raise GproError('its answer made no sense') from error

    def file(self, print_id: str) -> bytes:
        return self.call('get_print_run_file', {'print_id': print_id}, 90)

    def program(self) -> bytes:
        return self.call('get_print_helper_program', {}, 60)


class Helper:

    def __init__(self, gpro: Gpro, folder: Path, connect: Callable = Printer, updates=None):
        """
        Args:
            folder: Where it keeps the printers' certificates
            updates: Gets new versions of this program, if it is installed (updates.py)
        """
        self.gpro, self.make_printer, self.updates = gpro, connect, updates
        folder.mkdir(parents=True, exist_ok=True)
        self.saved = folder / 'certificates.json'
        try:
            self.certificates = json.loads(self.saved.read_text())
        except (OSError, ValueError):
            self.certificates = {}
        self.printers: Dict[int, Printer] = {}
        self.reports: List[Dict] = []
        self.lock = threading.Lock()
        self.turned_at = time.monotonic()

    def remember(self) -> None:
        with self.lock:
            new = self.saved.with_suffix('.new')
            new.write_text(json.dumps(self.certificates))
            os.replace(new, self.saved)

    def turn(self) -> bool:
        """One check-in, and what follows from it. True if there is a new version to start."""
        for printer in self.printers.values():
            printer.connect()
        with self.lock:
            reports = list(self.reports)
        said = self.gpro.check_in(reports=reports,
                                  printers=[printer.status() for printer in self.printers.values()])
        with self.lock:     # GPRO has heard these; more may have come since
            self.reports = self.reports[len(reports):]
        self._keep(said['printers'])
        if said['print']:
            printer = self.printers.get(said['print']['printer_id'])
            if printer:
                printer.sending = True      # from now, so that nothing closes or updates under it
            threading.Thread(target=self._send, args=(said['print'], printer)).start()
        if self.updates:
            self.updates.working()
            if not self.reports and not any(printer.sending for printer in self.printers.values()):
                return self.updates.get(said['version'], self.gpro)
        return False

    def _keep(self, wanted: List[Dict]) -> None:
        """Be connected to these printers and no others. One that is being sent to is left alone."""
        wanted = {details['id']: details for details in wanted}
        for id, printer in list(self.printers.items()):
            if wanted.get(id) != printer.details and not printer.sending:
                printer.close()
                del self.printers[id]
        for id, details in wanted.items():
            if id not in self.printers:
                self.printers[id] = self.make_printer(details, self.certificates, self.remember)

    def _send(self, job: Dict, printer: Optional[Printer]) -> None:
        """Send one print, and say how it went."""
        state, problem = 'printing', None
        log.info('Sending print %s', job['id'])
        try:
            if not printer:
                raise CouldNotSend('The lab Mac is not connected to that printer yet. Send it again.')
            try:
                content = self.gpro.file(job['id'])
            except GproError as error:
                raise CouldNotSend('The lab Mac could not get the file from GPRO. Send it again.') from error
            printer.print(job['id'], job['part_name'], job['spool'], content)
        except CouldNotSend as error:
            state, problem = 'failed', str(error)
        except MayHaveStarted as error:
            state, problem = 'unknown', str(error)
        except Exception:
            log.exception('Sending a print went wrong')
            state, problem = 'unknown', 'Something went wrong while sending it. Go and look at the printer.'
        log.info('Print %s: %s %s', job['id'], state, problem or '')
        with self.lock:
            self.reports.append({'print_id': job['id'], 'state': state, 'problem': problem})
        if printer:
            printer.sending = False

    def run(self, stop: threading.Event) -> None:
        """Until told to stop, or there is a new version to start."""
        last = None
        while not stop.is_set():
            said, wait = 'Connected to GPRO', EVERY
            try:
                if self.turn():
                    log.info('Starting the new version')
                    break
            except GproError as error:
                said, wait = f'GPRO: {error}', EVERY * 3
            except Exception:
                log.exception('Something went wrong')
                said, wait = 'Trying again', EVERY * 3
            if said != last:
                log.info(said)
            last, self.turned_at = said, time.monotonic()
            stop.wait(wait)
        for printer in self.printers.values():
            printer.close()

    def watch(self) -> None:
        """End the program if it gets stuck: the Mac starts it again. Runs beside ``run``."""
        while True:
            before = time.monotonic()
            time.sleep(20)
            if time.monotonic() - before > 60:
                self.turned_at = time.monotonic()       # the Mac was asleep, not this stuck
            elif time.monotonic() - self.turned_at > STUCK_AFTER:
                log.error('Stuck. Starting again')
                os._exit(1)
