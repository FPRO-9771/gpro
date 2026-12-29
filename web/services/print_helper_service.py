"""The lab computers that send prints to the 3D printers: setting them up, their keys, and the
program they run (print_helper/).

A mentor gets a code, good for a couple of hours, and pastes one line with it into each computer.
Each then has a key of its own, so one can be stopped without touching the others.
"""
import hashlib
import io
import secrets
import zipfile
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from flask import current_app
from itsdangerous import BadData, URLSafeTimedSerializer

from web.extensions import db
from web.models import PrintHelper
from web.services import print_run_service
from web.services.errors import InvalidError, NotFoundError

PROGRAM = Path(__file__).resolve().parents[2] / 'print_helper'


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class PrintHelperService:

    CODE_HOURS = 2

    @staticmethod
    def _signer() -> URLSafeTimedSerializer:
        return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='print-helper-setup')

    @staticmethod
    def setup_code(by: Optional[str]) -> str:
        return PrintHelperService._signer().dumps(by or '')

    @staticmethod
    def enroll(code: str, computer: str, id: Optional[str] = None) -> Dict:
        """Give a computer a key. One that was set up before keeps its place in the list.

        Raises:
            InvalidError: If the code is wrong or too old
        """
        try:
            by = PrintHelperService._signer().loads(code, max_age=PrintHelperService.CODE_HOURS * 3600)
        except BadData:
            raise InvalidError('That setup line is too old. Get a new one from GPRO: Settings > 3D '
                               'Printers > Set Up a Mac.') from None
        helper = db.session.get(PrintHelper, id) if id else None
        if not helper:
            helper = PrintHelper()
            db.session.add(helper)
        key = secrets.token_urlsafe(32)
        helper.computer, helper.key_hash = computer.strip() or 'A Mac', _hash(key)
        helper.set_up_by, helper.set_up_at = by or None, _now()
        db.session.commit()
        return {'id': helper.id, 'key': key}

    @staticmethod
    def by_key(key: str) -> Optional[PrintHelper]:
        return PrintHelper.query.filter_by(key_hash=_hash(key)).first() if key else None

    @staticmethod
    def checked_in(id: str) -> None:
        """Remember when it was last on, but not every few seconds: every change is saved to storage."""
        helper = db.session.get(PrintHelper, id)
        if not helper.last_seen or _now() - helper.last_seen > timedelta(hours=1):
            helper.last_seen = _now()
            db.session.commit()

    @staticmethod
    def get_all() -> List[Dict]:
        """Every computer that is set up, by name."""
        return [{'id': helper.id, 'computer': helper.computer, 'set_up_by': helper.set_up_by,
                 'on': print_run_service.seen(helper.id), 'last_seen': helper.last_seen}
                for helper in PrintHelper.query.order_by(db.func.lower(PrintHelper.computer))]

    @staticmethod
    def forget(id: str) -> None:
        """Its key stops working at once."""
        helper = db.session.get(PrintHelper, id)
        if not helper:
            raise NotFoundError('Computer')
        db.session.delete(helper)
        db.session.commit()

    @staticmethod
    @lru_cache(maxsize=1)
    def program() -> Dict:
        """The helper program as a zip, and its version: a hash of the zip."""
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as made:
            for file in sorted(PROGRAM.glob('*.py')):
                # A fixed date, so the same program is always the same zip
                made.writestr(zipfile.ZipInfo(f'print_helper/{file.name}', (2026, 1, 1, 0, 0, 0)),
                              file.read_bytes(), zipfile.ZIP_DEFLATED)
        return {'content': out.getvalue(), 'version': hashlib.sha256(out.getvalue()).hexdigest()}

    @staticmethod
    def script(name: str, url: str) -> str:
        """install.sh or remove.sh, for this GPRO."""
        return (PROGRAM / f'{name}.sh').read_text().replace('@GPRO_URL@', url)
