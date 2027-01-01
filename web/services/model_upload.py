"""Addresses to upload one model's file to, for an AI app: it can't send a file in a tool call.

An address says who asked and where the part goes, signed with SECRET_KEY, so nothing is stored
and nobody has to sign in to use it. It lasts a few minutes. One for a new part carries the part's
id, so it makes one part however often it is used.
"""
import logging
import uuid
from typing import Dict, Optional
from urllib.parse import urlencode

from flask import current_app, request
from itsdangerous import BadData, URLSafeTimedSerializer

from web.services.errors import InvalidError, ServiceError
from web.services.original_file import OriginalFile
from web.services.print_service import PrintService
from web.services.project_service import ProjectService

log = logging.getLogger(__name__)

MINUTES = 15        # as long as fpro.team's own addresses, which these carry


def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='model-upload')


class ModelUpload:

    @staticmethod
    def start(actor: Optional[str], file_name: str, units: str, id: Optional[str] = None,
              name: Optional[str] = None, project_id: Optional[int] = None,
              category: Optional[str] = None, ticket: Optional[str] = None) -> Dict:
        """
        Args:
            ticket: The pass of the person Claude works for, to keep the file at fpro.team. It is used
                here and never put in the address, which anyone could read
            id: The part whose file to replace. Without it, the rest say what the new part is

        Returns:
            'url' to send the file to, 'page' where a person can do it instead, and 'minutes'
        """
        said = {'file_name': file_name, 'units': units}
        if id:
            part = PrintService.require_uploaded(id)
            page = f'prints/{id}'
        else:
            part = None
            ProjectService.require(project_id)
            place = {'name': name, 'project_id': project_id, 'category': category}
            page = f'prints/new?{urlencode(place)}'
            said.update(place)
        try:
            said['keep_at'] = OriginalFile.address(file_name, part.name if part else name, part, ticket)
        except ServiceError as problem:
            log.warning('An upload will not keep its file: %s', problem.message)
        token = _signer().dumps({**said, 'id': id or str(uuid.uuid4()), 'new': not id, 'actor': actor})
        return {'url': f'{request.url_root}prints/upload/{token}', 'page': f'{request.url_root}{page}',
                'minutes': MINUTES}

    @staticmethod
    def read(token: str) -> Dict:
        """What ``start`` was told, and 'id', 'new' and 'actor'."""
        try:
            return _signer().loads(token, max_age=MINUTES * 60)
        except BadData:
            raise InvalidError(f'This address has expired: it lasts {MINUTES} minutes. Ask for another.')
