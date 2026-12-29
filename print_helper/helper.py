"""Checks in with GPRO every few seconds, and does what it says."""
import json
import logging
import os
import threading
import uuid
from pathlib import Path
from typing import Callable, Dict, List
from urllib.parse import urlsplit

import requests

from print_helper.bambu import CouldNotSend, MayHaveStarted, Printer

EVERY = 3       # Seconds between check-ins

log = logging.getLogger('print_helper')


class Gpro:
    """GPRO's side of the conversation."""

    def __init__(self, url: str, key: str):
        address = urlsplit(url)
        if address.scheme != 'https' and address.hostname not in ('localhost', '127.0.0.1'):
            raise ValueError('GPRO_URL has to start with https://')
        self.url = url.rstrip('/')
        self.headers = {'Authorization': f'Bearer {key}'}

    def _call(self, op: str, data: Dict, timeout: float) -> requests.Response:
        # No redirects: they could carry the key somewhere else
        response = requests.post(f'{self.url}/helper/ops/{op}', json=data, headers=self.headers,
                                 timeout=timeout, allow_redirects=False)
        response.raise_for_status()
        if response.status_code != 200:
            raise requests.HTTPError(f'GPRO answered {response.status_code}')
        return response

    def check_in(self, **said) -> Dict:
        return self._call('check_in_print_helper', said, 15).json()['data']

    def file(self, print_id: str) -> bytes:
        return self._call('get_print_run_file', {'print_id': print_id}, 90).content


class Helper:

    def __init__(self, gpro: Gpro, folder: Path, connect: Callable = Printer):
        """``folder`` is where it keeps its name, and the printers' certificates."""
        self.gpro, self.folder, self.make_printer = gpro, folder, connect
        folder.mkdir(parents=True, exist_ok=True)
        self.saved = folder / 'helper.json'
        self.memory = json.loads(self.saved.read_text()) if self.saved.exists() else {}
        self.memory.setdefault('name', str(uuid.uuid4()))
        self.memory.setdefault('certificates', {})
        self.remember()
        self.printers: Dict[int, Printer] = {}
        self.reports: List[Dict] = []
        self.lock = threading.Lock()

    def remember(self) -> None:
        with_new = self.saved.with_suffix('.new')
        with_new.write_text(json.dumps(self.memory))
        os.replace(with_new, self.saved)

    def turn(self) -> None:
        """One check-in, and what follows from it."""
        for printer in self.printers.values():
            printer.connect()
        with self.lock:
            reports = list(self.reports)
        said = self.gpro.check_in(helper=self.memory['name'], reports=reports,
                                  printers=[printer.status() for printer in self.printers.values()])
        with self.lock:     # GPRO has heard these; more may have come since
            self.reports = self.reports[len(reports):]
        self._keep(said['printers'])
        if said['print']:
            threading.Thread(target=self._send, args=(said['print'],)).start()

    def _keep(self, wanted: List[Dict]) -> None:
        """Be connected to these printers and no others. One that is being sent to is left alone."""
        wanted = {details['id']: details for details in wanted}
        for id, printer in list(self.printers.items()):
            if wanted.get(id) != printer.details and not printer.sending:
                printer.close()
                del self.printers[id]
        for id, details in wanted.items():
            if id not in self.printers:
                self.printers[id] = self.make_printer(details, self.memory['certificates'], self.remember)

    def _send(self, job: Dict) -> None:
        """Send one print, and say how it went."""
        printer, state, problem = self.printers.get(job['printer_id']), 'printing', None
        log.info('Sending print %s', job['id'])
        if printer:
            printer.sending = True
        try:
            if not printer:
                raise CouldNotSend('The computer in the lab is not connected to that printer yet.')
            try:
                content = self.gpro.file(job['id'])
            except requests.RequestException as error:
                raise CouldNotSend('The lab computer could not get the file from GPRO.') from error
            printer.print(job['id'], job['part_name'], job['spool'], content)
        except CouldNotSend as error:
            state, problem = 'failed', str(error)
        except MayHaveStarted as error:
            state, problem = 'unknown', str(error)
        except Exception:
            log.exception('Sending a print went wrong')
            state, problem = 'unknown', 'Something went wrong while sending it. Go and look at the printer.'
        finally:
            if printer:
                printer.sending = False
        log.info('Print %s: %s %s', job['id'], state, problem or '')
        with self.lock:
            self.reports.append({'print_id': job['id'], 'state': state, 'problem': problem})

    def run(self, stop: threading.Event) -> None:
        """Until told to stop."""
        well = None
        while not stop.is_set():
            try:
                self.turn()
                if well is not True:
                    log.info('Connected to GPRO')
                well = True
            except (requests.RequestException, KeyError, ValueError) as error:
                if well is not False:
                    log.warning('GPRO is not answering: %s', error)
                well = False
            stop.wait(EVERY)
        for printer in self.printers.values():
            printer.close()
