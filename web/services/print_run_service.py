"""Prints sent to the 3D printers, and what the printers are doing.

GPRO can't reach a printer. A helper on a lab computer checks in every few seconds: it says
what the printers are doing and is handed a print that is waiting. One helper at a time is in
charge; if it stops checking in, the next one to do so takes over.

What the printers are doing is kept in memory, not the database, which is copied whole to
storage on every change. GPRO runs as one process, so there is one copy.
"""
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Dict, List, Optional

from slicer import slicing
from web.extensions import db
from web.models import Printer, PrintRun
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.print_service import PrintService
from web.services.printer_service import PrinterService

IN_CHARGE_FOR = 20      # Seconds without checking in before another helper takes over
FRESH_FOR = 30          # Seconds a printer's status is believed for
WAIT_FOR = timedelta(minutes=2)     # A print no helper took. Later, the bed may not be clear
SEND_FOR = timedelta(minutes=6)     # A print handed over and never heard of again
ACTIVE = ('waiting', 'sending', 'printing')
OUTSIDE_SPOOL = 254     # The spool that isn't on an AMS

_lock = threading.RLock()
_helper: Dict = {}              # name, at
_status: Dict[int, Dict] = {}   # by printer id


def forget() -> None:
    """Start with no helper and no status, as GPRO does. For tests."""
    with _lock:
        _helper.clear()
        _status.clear()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)   # as the database gives them back


def _change(run: PrintRun, state: str, problem: Optional[str] = None) -> None:
    run.state, run.problem, run.changed_at = state, problem and problem[:300], _now()


class PrintRunService:

    # --- For people ---

    @staticmethod
    def printers() -> List[Dict]:
        """What each printer is doing, by name. 'offline' if no helper has said lately."""
        with _lock:
            PrintRunService._tidy()
            return [PrintRunService._shown(printer) for printer in PrinterService.get_all()]

    @staticmethod
    def _shown(printer: Printer) -> Dict:
        status = _status.get(printer.id)
        if not status or time.monotonic() - status['at'] > FRESH_FOR:
            status = {'state': 'offline', 'problem': 'No computer in the lab is connected to it.'}
        run = PrintRunService._active(printer.id)
        last = PrintRun.query.filter(
            PrintRun.printer_id == printer.id, PrintRun.state.not_in(ACTIVE)).order_by(
            PrintRun.changed_at.desc()).first()
        return {'spools': [], **status, 'printer_id': printer.id, 'name': printer.name,
                'run': run, 'last': last}

    @staticmethod
    def _active(printer_id: int) -> Optional[PrintRun]:
        return PrintRun.query.filter(
            PrintRun.printer_id == printer_id, PrintRun.state.in_(ACTIVE)).first()

    @staticmethod
    def send(id: str, printer_id: int, spool: int, sent_by: Optional[str], **choices) -> PrintRun:
        """Put a print in the list, for a helper to send to the printer now."""
        about = PrintService.prepare(id, **choices)     # before the lock: it can take a while
        part = PrintService.require(id)
        with _lock:
            PrintRunService._tidy()
            printer = PrinterService.require(printer_id)
            now = PrintRunService._shown(printer)
            if now['run']:
                raise ConflictError(f'{printer.name} is busy with {now["run"].part_name}, sent by '
                                    f'{now["run"].sent_by or "someone"}.')
            if now['state'] == 'offline':
                raise ConflictError(f'GPRO cannot reach {printer.name}. {now["problem"] or ""}'.strip())
            if now['state'] != 'free':
                raise ConflictError(f'{printer.name} is busy.')
            chosen = next((each for each in now['spools'] if each['id'] == spool), None)
            if not chosen:
                raise InvalidError('That filament is no longer in the printer. Choose again.')
            wanted = slicing.presets()['filaments'][choices['filament']]
            if chosen['type'] and chosen['type'] != wanted['expect']['filament_type']:
                raise InvalidError(f'That spool is {chosen["type"]}, and this print is for {wanted["label"]}.')
            run = PrintRun(printed_part_id=part.id, part_name=part.name, printer_id=printer.id,
                           printer_name=printer.name, sent_by=sent_by, spool=spool,
                           copies=choices['copies'], file=PrintService.file_name(id, **choices),
                           seconds=about['seconds'], grams=about['grams'])
            db.session.add(run)
            db.session.commit()
            return run

    @staticmethod
    def require(id: str) -> PrintRun:
        run = db.session.get(PrintRun, id)
        if not run:
            raise NotFoundError('Print')
        return run

    @staticmethod
    def get(id: str) -> Dict:
        """A print, and how far along it is if it is printing."""
        with _lock:
            PrintRunService._tidy()
            return PrintRunService._with_progress(PrintRunService.require(id))

    @staticmethod
    def of_part(printed_part_id: str, most: int = 10) -> List[Dict]:
        """A part's latest prints, newest first."""
        with _lock:
            PrintRunService._tidy()
            return [PrintRunService._with_progress(run) for run in PrintRun.query.filter_by(
                printed_part_id=printed_part_id).order_by(PrintRun.created_at.desc()).limit(most)]

    @staticmethod
    def _with_progress(run: PrintRun) -> Dict:
        shown = {column.name: getattr(run, column.name) for column in PrintRun.__table__.columns}
        status = _status.get(run.printer_id) if run.state == 'printing' else None
        if status and time.monotonic() - status['at'] <= FRESH_FOR:
            shown.update({key: status.get(key) for key in ('step', 'percent', 'minutes_left')},
                         paused=status['state'] == 'paused', problem=status.get('problem'))
        return shown

    @staticmethod
    def cancel(id: str) -> PrintRun:
        """Take back a print no helper has started on. After that, stop it at the printer."""
        with _lock:
            run = PrintRunService.require(id)
            if run.state != 'waiting':
                raise ConflictError('It is too late to take this back. Press Stop on the printer.')
            _change(run, 'cancelled')
            db.session.commit()
            return run

    # --- For the helper ---

    @staticmethod
    def check_in(helper: str, printers: List[Dict], reports: List[Dict]) -> Dict:
        """
        Hear from a helper, and tell it what to do.

        Args:
            helper: A name of its own for this helper
            printers: What each printer it is connected to is doing
            reports: How prints it was handed have gone: print_id, state and problem

        Returns:
            'in_charge'; and if it is, the 'printers' to connect to and a 'print' to send, or None
        """
        with _lock:
            for report in reports:      # Even from one no longer in charge: it did the sending
                PrintRunService._heard(report)
            if _helper and _helper['name'] != helper and time.monotonic() - _helper['at'] < IN_CHARGE_FOR:
                db.session.commit()
                return {'in_charge': False, 'printers': [], 'print': None}
            _helper.update(name=helper, at=time.monotonic())
            for status in printers:
                _status[status['printer_id']] = {**status, 'at': time.monotonic()}
                PrintRunService._follow(status)
            PrintRunService._tidy()
            run = PrintRun.query.filter_by(state='waiting').order_by(PrintRun.created_at).first()
            if run:     # Only ever handed over once, so nothing can start twice
                _change(run, 'sending')
            db.session.commit()
            return {'in_charge': True, 'print': run,
                    'printers': [printer for printer in PrinterService.get_all()
                                 if printer.ip_address and printer.access_code]}

    @staticmethod
    def _heard(report: Dict) -> None:
        run = db.session.get(PrintRun, report['print_id'])
        if run and run.state in ('sending', 'unknown'):
            _change(run, report['state'], report.get('problem'))

    @staticmethod
    def _follow(status: Dict) -> None:
        """Work out from a printer's status whether its print has ended."""
        run = PrintRun.query.filter_by(printer_id=status['printer_id'], state='printing').first()
        if not run or status['state'] == 'offline' or status.get('print_id') == run.id and status[
                'state'] in ('printing', 'paused'):
            return
        ended = status.get('ended') if status.get('print_id') == run.id else None
        if ended == 'done':
            _change(run, 'done')
        elif ended == 'failed':
            _change(run, 'failed', status.get('problem') or 'It was stopped at the printer.')
        else:
            _change(run, 'unknown', 'GPRO lost track of this print. Go and look at the printer.')

    @staticmethod
    def _tidy() -> None:
        """Give up on prints that have waited too long."""
        for run in PrintRun.query.filter(PrintRun.state.in_(('waiting', 'sending'))):
            if run.state == 'waiting' and _now() - run.changed_at > WAIT_FOR:
                _change(run, 'expired', 'No computer in the lab sent it in time. Check the bed is still '
                                        'empty, then send it again.')
            elif run.state == 'sending' and _now() - run.changed_at > SEND_FOR:
                _change(run, 'unknown', 'The computer sending it stopped answering. Go and look at the '
                                        'printer before sending it again.')
        db.session.commit()

    @staticmethod
    def file(id: str) -> Dict:
        """The print file of a print being sent."""
        run = PrintRunService.require(id)
        if run.state != 'sending':
            raise ConflictError('That print is not being sent.')
        return {'content': PrintService.kept(run.file), 'filename': f'{run.file}.gcode.3mf',
                'mimetype': 'model/3mf'}

    @staticmethod
    def picture(id: str) -> Dict:
        run = PrintRunService.require(id)
        return {'content': PrintService.kept(run.file, picture=True), 'filename': 'print.png',
                'mimetype': 'image/png'}
