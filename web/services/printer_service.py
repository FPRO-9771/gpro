"""The team's 3D printers: their names, and how to connect to them."""
import ipaddress
import re
from typing import Dict, List

from web.extensions import db
from web.models import Printer, PrintRun
from web.services.errors import ConflictError, InvalidError, NotFoundError


def _clean(field: str, value) -> str | None:
    """A field as it is stored: trimmed, blank is None. Raises InvalidError if it can't be right."""
    value = (value or '').strip()
    if not value:
        if field == 'name':
            raise InvalidError('A printer needs a name')
        return None
    if field == 'ip_address':
        try:
            return str(ipaddress.IPv4Address(value))
        except ValueError:
            raise InvalidError('An IP address looks like 192.168.1.50') from None
    if field in ('access_code', 'serial_number'):
        value = re.sub(r'\s+', '', value)
        if not re.fullmatch(r'[A-Za-z0-9]+', value):
            raise InvalidError(f'The {field.replace("_", " ")} is only letters and numbers')
    return value.upper() if field == 'serial_number' else value


class PrinterService:

    @staticmethod
    def get_all() -> List[Printer]:
        """Every printer, by name."""
        return Printer.query.order_by(db.func.lower(Printer.name)).all()

    @staticmethod
    def any() -> bool:
        """Whether there are any, so the menu shows them."""
        return db.session.query(Printer.id).first() is not None

    @staticmethod
    def require(printer_id: int) -> Printer:
        printer = db.session.get(Printer, printer_id)
        if not printer:
            raise NotFoundError('Printer')
        return printer

    @staticmethod
    def create(fields: Dict) -> Printer:
        printer = Printer()
        PrinterService._set(printer, {'name': None, **fields})
        db.session.add(printer)
        db.session.commit()
        return printer

    @staticmethod
    def update(printer_id: int, changes: Dict) -> Printer:
        """Change the fields given. None clears one."""
        printer = PrinterService.require(printer_id)
        PrinterService._set(printer, changes)
        db.session.commit()
        return printer

    @staticmethod
    def delete(printer_id: int) -> None:
        printer = PrinterService.require(printer_id)
        # GPRO can't follow a print on it any more
        PrintRun.query.filter_by(printer_id=printer_id).filter(
            PrintRun.state.in_(('waiting', 'sending', 'printing'))).update({
                'state': 'unknown', 'problem': f'{printer.name} was removed from GPRO.'})
        PrintRun.query.filter_by(printer_id=printer_id).update({'printer_id': None})
        db.session.delete(printer)
        db.session.commit()

    @staticmethod
    def _set(printer: Printer, fields: Dict) -> None:
        cleaned = {field: _clean(field, value) for field, value in fields.items()}
        name = cleaned.get('name')
        if name and any(other.id != printer.id and other.name.lower() == name.lower()
                        for other in PrinterService.get_all()):
            raise ConflictError(f'There is already a printer called "{name}"')
        for field, value in cleaned.items():
            setattr(printer, field, value)
