"""The file a printed part was made from, as someone sent it. GPRO prints from its own copy of the shape,
so this is for what that can't do: putting the part in Onshape, or sending it on.

fpro.team keeps it, as it does a project's documents (document_service.py), all in one folder. GPRO keeps
only its id (``PrintedPart.original``). Printing never depends on it: if it can't be kept the part is made
all the same, and the person is told.
"""
import logging
from typing import Dict, Optional

import requests
from flask import current_app

from web.extensions import db
from web.models import PrintedPart
from web.services.document_service import UNREACHABLE, DocumentService
from web.services.errors import ConflictError, NotFoundError, ServiceError

log = logging.getLogger(__name__)

SECONDS = 60
NOT_KEPT = ("The original file wasn't kept: {} The part prints all the same. To keep the file, send it again with "
            'Replace the file.')
NO_ANSWER = "fpro.team, which keeps them, didn't answer."


class OriginalFile:

    @staticmethod
    def url(part: PrintedPart) -> Optional[str]:
        """Where someone who is signed in downloads it, if it was kept."""
        return f'{current_app.config["FPRO_URL"]}/documents/{part.original}' if part.original else None

    @staticmethod
    def address(file_name: str, name: str, part: Optional[PrintedPart] = None,
                ticket: Optional[str] = None) -> str:
        """Where to send one: for ``part``, a newer version of the one it has, if that is still there.

        Raises:
            ServiceError: If fpro.team says no, or nothing
        """
        if part and part.original:
            try:
                return DocumentService.start_upload(file_name, document_id=part.original, ticket=ticket)['url']
            except (NotFoundError, ConflictError):
                pass
        return DocumentService.start_print_upload(file_name, name, ticket)['url']

    @staticmethod
    def keep(part: PrintedPart, file: bytes, address: Optional[str] = None) -> Optional[str]:
        """
        Send a part's file to be kept.

        Args:
            address: From ``address``. Default: one for whoever is signed in

        Returns:
            Why it wasn't kept, in words for the person, or None if it was
        """
        try:
            kept = OriginalFile._send(address or OriginalFile.address(part.file_name, part.name, part), file)
        except ServiceError as problem:
            # What is said about a project's documents doesn't suit a part that was made
            return NOT_KEPT.format(NO_ANSWER if problem.message == UNREACHABLE else problem.message)
        part.original = kept['id']
        db.session.commit()
        if kept.get('removed_by'):
            return 'Someone removed the original file at fpro.team. The new one is there too: open it to put it back.'
        return None

    @staticmethod
    def _send(address: str, file: bytes) -> Dict:
        if not address.startswith(f'{current_app.config["FPRO_URL"]}/api/documents/uploads/'):
            raise ServiceError("That isn't an address at fpro.team.")
        try:
            reply = requests.put(address, data=file, timeout=SECONDS, allow_redirects=False)
            answer = reply.json()
            if reply.ok:
                return {'id': answer['id'], 'removed_by': answer.get('removed_by')}
            words = answer['error']
        except (requests.RequestException, ValueError, KeyError, TypeError) as problem:
            log.warning('fpro.team did not keep a file: %s', type(problem).__name__)
            raise ServiceError(NO_ANSWER) from problem
        raise ServiceError(words)

    @staticmethod
    def forget(original: Optional[str], ticket: Optional[str] = None) -> None:
        """Remove the file of a part that was deleted. It can be put back at fpro.team. If there is no
        answer it stays there."""
        if not original:
            return
        try:
            DocumentService.remove(original, ticket)
        except ServiceError as problem:
            log.warning('The file of a deleted part is still at fpro.team: %s', problem.message)
