"""Prints sent to the 3D printers, and what the printers are doing.

GPRO can't reach a printer. The helper on each lab computer checks in every few seconds. Each
printer is one helper's at a time: that one says what it is doing, and is handed its prints. If it
goes quiet, or can't reach the printer, another helper gets the printer.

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

QUIET_FOR = 20          # Seconds without checking in before a helper is taken to be off
OUT_OF_REACH_FOR = 30   # Seconds a helper gets to reach a printer before another tries
FRESH_FOR = 30          # Seconds a printer's status is believed for
WAIT_FOR = timedelta(minutes=2)     # A print no helper took. Later, the bed may not be clear
SEND_FOR = timedelta(minutes=6)     # A print handed over and never heard of again
STAGES = ('warm', 'load', 'clean', 'print')
ACTIVE = ('waiting', 'sending', 'printing')

_lock = threading.RLock()
_seen: Dict[str, float] = {}    # when each helper last checked in, by id
_charge: Dict[int, Dict] = {}   # by printer id: helper, since, and lost: when it lost the printer
_tried: Dict[tuple, float] = {}     # when each (printer, helper) was last given a go
_status: Dict[int, Dict] = {}   # by printer id
_reached: Dict[str, int] = {}   # the furthest stage each print has got to, by print id
_troubled: Dict[str, str] = {}  # what was last wrong with each print, by print id


def forget() -> None:
    """Start with no helper and no status, as GPRO does. For tests."""
    with _lock:
        for kept in (_seen, _charge, _tried, _status, _reached, _troubled):
            kept.clear()


def seen(helper: str) -> bool:
    """Whether a helper is on."""
    return time.monotonic() - _seen.get(helper, -1e9) < QUIET_FOR


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)   # as the database gives them back


_started = _now()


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
        trouble = None
        if not status or time.monotonic() - status['at'] > FRESH_FOR:
            status = {'state': 'offline'}
        if status['state'] == 'offline':
            charge = _charge.get(printer.id)
            if not any(map(seen, list(_seen))):
                trouble, problem = 'computer', 'No lab Mac is connected to GPRO.'
            elif not (printer.ip_address and printer.access_code):
                trouble, problem = 'settings', 'A mentor still has to add its IP address and access code.'
            elif charge and not charge['lost'] and time.monotonic() - charge['since'] < OUT_OF_REACH_FOR:
                trouble, problem = 'connecting', 'Connecting to it. This takes a few seconds.'
            else:
                trouble = 'details' if status.get('wrong_details') else 'printer'
                problem = status.get('problem') or 'It is not answering.'
            status = {**status, 'problem': problem}
        run = PrintRunService._active(printer.id)
        last = PrintRun.query.filter(
            PrintRun.printer_id == printer.id, PrintRun.state.not_in(ACTIVE)).order_by(
            PrintRun.changed_at.desc()).first()
        return {'spools': [], **status, **PrintRunService._progress(status, run), 'trouble': trouble, 'ip_address': printer.ip_address,
                'printer_id': printer.id, 'name': printer.name,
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
        shown = {'ask_good': run.ask_good,
                 **{column.name: getattr(run, column.name) for column in PrintRun.__table__.columns}}
        status = _status.get(run.printer_id) if run.state == 'printing' else None
        if status and time.monotonic() - status['at'] <= FRESH_FOR:
            shown.update(PrintRunService._progress(status, run),
                         paused=status['state'] == 'paused',
                         **{key: status.get(key) for key in ('problem', 'fix', 'code')},
                         urgent=bool(status.get('urgent')))
        return shown

    @staticmethod
    def _progress(status: Dict, run: Optional[PrintRun]) -> Dict:
        """How far along a printer is. The printer counts warming up in its percentage, a third
        of a small print, so that part is taken off once it is printing."""
        stage, percent = status.get('stage'), status.get('percent')
        if run and run.id in _reached:
            stage = STAGES[_reached[run.id]]
        if stage == 'print' and percent is not None:
            before = PrintService.percent_before_printing(run.file) if run else 0
            percent = max(0, round((percent - before) * 100 / (100 - before)))
        return {'stage': stage, 'percent': percent,
                **{key: status.get(key) for key in ('step', 'layer', 'layers', 'minutes_left')}}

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
            helper: The helper's id
            printers: What each printer it was given is doing
            reports: How prints it was handed have gone: print_id, state and problem

        Returns:
            The 'printers' that are this helper's now, and a 'print' to send, or None
        """
        with _lock:
            _seen[helper] = time.monotonic()
            for report in reports:      # Even about a printer that isn't its any more: it did the sending
                PrintRunService._heard(report)
            for status in printers:
                charge = _charge.get(status['printer_id'])
                if charge and charge['helper'] == helper:
                    _status[status['printer_id']] = {**status, 'at': time.monotonic()}
                    charge['lost'] = (charge['lost'] or time.monotonic()) if status['state'] == 'offline' else None
                    PrintRunService._reach(status)
                    PrintRunService._follow(status)
            PrintRunService._tidy()
            ours = [printer for printer in PrinterService.get_all()
                    if printer.ip_address and printer.access_code and PrintRunService._gets(helper, printer.id)]
            # Only once this helper has said the printer is free, so it is connected to it
            free = [printer.id for printer in ours if _status.get(printer.id, {}).get('state') == 'free']
            run = PrintRun.query.filter(PrintRun.state == 'waiting', PrintRun.printer_id.in_(free)).order_by(
                PrintRun.created_at).first()
            if run:     # Only ever handed over once, so nothing can start twice
                _change(run, 'sending')
            db.session.commit()
            return {'printers': ours, 'print': run}

    @staticmethod
    def _gets(helper: str, printer_id: int) -> bool:
        """Whether a printer is this helper's, giving it the printer if it is up for grabs."""
        now, charge = time.monotonic(), _charge.get(printer_id)
        if charge and charge['helper'] == helper:
            return True
        if charge and seen(charge['helper']):
            if not charge['lost'] or now - charge['lost'] < OUT_OF_REACH_FOR:
                return False
            if PrintRun.query.filter_by(printer_id=printer_id, state='sending').first():
                return False
            # Whoever's last go was longest ago, so that they all get one
            others = [other for other in _seen if seen(other) and other != charge['helper']]
            if helper != min(others, key=lambda other: _tried.get((printer_id, other), -1e9)):
                return False
        _charge[printer_id] = {'helper': helper, 'since': now, 'lost': None}
        _tried[printer_id, helper] = now
        _status.pop(printer_id, None)
        return True

    @staticmethod
    def _reach(status: Dict) -> None:
        """Remember how far a print has got, so that no step is unticked: a printer goes back to
        finding its position after it has cleaned its nozzle."""
        print_id = status.get('print_id')
        if print_id and status['state'] in ('printing', 'paused'):
            if status.get('problem'):
                _troubled[print_id] = status['problem']
            elif status['state'] == 'printing':
                _troubled.pop(print_id, None)       # put right
        if status['state'] == 'free':
            _reached.pop(print_id, None)
        elif print_id and status.get('stage'):
            _reached[print_id] = max(_reached.get(print_id, 0), STAGES.index(status['stage']))

    @staticmethod
    def _heard(report: Dict) -> None:
        run = db.session.get(PrintRun, report['print_id'])
        if run and run.state in ('sending', 'unknown'):
            _change(run, report['state'], report.get('problem'))

    @staticmethod
    def _follow(status: Dict) -> None:
        """Work out from a printer's status whether its print has ended."""
        going = status['state'] in ('printing', 'paused')
        if going and status.get('print_id'):
            # The computer that sent it went off before it could say so
            sent = db.session.get(PrintRun, status['print_id'])
            if sent and sent.printer_id == status['printer_id'] and sent.state in ('sending', 'unknown'):
                _change(sent, 'printing')
        run = PrintRun.query.filter_by(printer_id=status['printer_id'], state='printing').first()
        if not run or status['state'] == 'offline' or going and status.get('print_id') == run.id:
            return
        ours = status.get('print_id') == run.id
        if not status.get('print_id'):
            # It ended while every Mac was off, and the printer only remembers what it was called
            ours = bool(status.get('part_name')) and status['part_name'].strip() == run.part_name.strip()
        ended = status.get('ended') if ours else None
        if ended == 'done':
            _change(run, 'done')
        elif ended == 'failed':
            # Stopped, it no longer says what was wrong
            wrong = status.get('problem') or _troubled.pop(run.id, None)
            _change(run, 'failed', f'It was stopped at the printer. {wrong or ""}'.strip())
        else:
            _change(run, 'unknown', 'GPRO lost track of this print. Go and look at the printer.')

    @staticmethod
    def _tidy() -> None:
        """Give up on prints that have waited too long."""
        for run in PrintRun.query.filter(PrintRun.state.in_(('waiting', 'sending'))):
            if run.state == 'waiting' and run.created_at < _started:
                # The GPRO before this one may have handed it over in its last seconds
                _change(run, 'unknown', 'GPRO was restarted as this was being sent. Go and look at the '
                                        'printer before sending it again.')
            elif run.state == 'waiting' and _now() - run.changed_at > WAIT_FOR:
                _change(run, 'expired', 'No lab Mac sent it in time. Check the bed is still '
                                        'empty, then send it again.')
            elif run.state == 'sending' and _now() - run.changed_at > SEND_FOR:
                _change(run, 'unknown', 'The Mac sending it stopped answering. Go and look at the '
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
        return PrintService.picture(PrintRunService.require(id).file)
