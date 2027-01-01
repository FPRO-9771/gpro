"""A project's documents. fpro.team keeps the files, and everything known about them: GPRO asks each
time, and stores nothing (web/fpro_documents.py, and docs/documents-for-gpro.md in the fpro-website repo).

``ticket`` is the pass of the person Claude works for. In the browser it is None, and the pass is in
the session.
"""
import logging
from typing import Callable, Dict, Optional

from flask import has_request_context, request

from web import fpro_documents
from web.models import Project
from web.services.errors import (
    ConflictError, DeniedError, InvalidError, NotFoundError, ServiceError
)
from web.services.project_service import ProjectService

log = logging.getLogger(__name__)

UNREACHABLE = "Documents can't be reached just now. The rest of GPRO works. Try again in a minute."
SIGN_IN = 'Sign in again to see the documents.'
LONGEST_NAME = 120      # as fpro.team has it
PRINT_FILES = {'folder': 'print-files', 'folder_name': '3D print files', 'folder_path': '/'}


def _ask(question: Callable, *args, **more) -> Dict:
    """Ask fpro.team, and report a refusal, or no answer, as a service does."""
    if not more.get('ticket') and not has_request_context():
        raise ServiceError(UNREACHABLE)     # From a command: there is nobody to ask it for
    try:
        return question(*args, **more)
    except fpro_documents.Refused as refusal:
        words = str(refusal)
        if refusal.status in (400, 413):
            raise InvalidError(words) from refusal
        if refusal.status == 403:
            raise DeniedError(SIGN_IN) from refusal
        if refusal.status == 404:
            raise NotFoundError('Document') from refusal
        if refusal.status in (409, 410):
            raise ConflictError(words) from refusal
        # 401 and 503: one of the two sites isn't set up. Nothing the person can do about it
        log.error('fpro.team refused GPRO its documents: %s %s', refusal.status, words)
        raise ServiceError(UNREACHABLE) from refusal
    except (OSError, ValueError) as problem:
        log.warning('No answer about documents from fpro.team: %s', problem)
        raise ServiceError(UNREACHABLE) from problem


def _page(project_id: int) -> str:
    return f'/projects/{project_id}'


class DocumentService:

    @staticmethod
    def get_all(project_id: int, removed: bool = False, ticket: Optional[str] = None) -> Dict:
        """A project's 'documents', the latest changed first, or its removed ones. Also, in bytes, the
        'largest' a file can be, and how 'large' one is before asking if it has to be."""
        ProjectService.require(project_id)
        return _ask(fpro_documents.listed, project_id, removed=removed, ticket=ticket)

    @staticmethod
    def start_upload(file_name: str, project_id: Optional[int] = None, document_id: Optional[str] = None,
                     name: str = '', ticket: Optional[str] = None) -> Dict:
        """
        An address at fpro.team to send one file to, for a new document in a project, or a newer
        version of one.

        Returns:
            'url', 'document' (its id), 'minutes' it works for, and 'page': where a person can add one
        """
        if (project_id is None) == (document_id is None):
            raise InvalidError('Say which project it is for, or which document it is a newer version of.')
        if document_id is not None:
            return {**_ask(fpro_documents.start_upload, file_name, document=document_id, ticket=ticket),
                    'page': None}
        project = ProjectService.require(project_id)
        return {**_ask(fpro_documents.start_upload, file_name, folder=project.id, folder_name=project.name,
                       folder_path=_page(project.id), name=name, ticket=ticket),
                'page': request.url_root.rstrip('/') + _page(project.id)}

    @staticmethod
    def start_print_upload(file_name: str, name: str, ticket: Optional[str] = None) -> Dict:
        """An address to send the file a printed part was made from (original_file.py). Those are in a
        folder of their own: on their projects' pages they would hide the documents people open."""
        return _ask(fpro_documents.start_upload, file_name, **PRINT_FILES, name=name[:LONGEST_NAME], ticket=ticket)

    @staticmethod
    def rename(id: str, name: str, ticket: Optional[str] = None) -> Dict:
        return _ask(fpro_documents.rename, id, name, ticket=ticket)

    @staticmethod
    def use_version(id: str, version: int, ticket: Optional[str] = None) -> Dict:
        """Go back to an older version: it becomes the newest."""
        return _ask(fpro_documents.use, id, version, ticket=ticket)

    @staticmethod
    def remove(id: str, ticket: Optional[str] = None) -> Dict:
        """Take a document off its project. It can be put back."""
        return _ask(fpro_documents.remove, id, ticket=ticket)

    @staticmethod
    def put_back(id: str, ticket: Optional[str] = None) -> Dict:
        return _ask(fpro_documents.put_back, id, ticket=ticket)

    @staticmethod
    def project_renamed(project: Project, ticket: Optional[str] = None) -> None:
        """Tell fpro.team, which shows the project's name too. If it doesn't answer, never mind."""
        try:
            _ask(fpro_documents.rename_folder, project.id, project.name, _page(project.id), ticket=ticket)
        except ServiceError as problem:
            log.warning('fpro.team still has the old name of project %s: %s', project.id, problem)

    @staticmethod
    def require_none(project_id: int, ticket: Optional[str] = None) -> None:
        """Raise ConflictError if a project that is to be deleted has documents. If fpro.team doesn't
        answer it isn't held up: they stay there, where anyone can see them."""
        try:
            documents = DocumentService.get_all(project_id, ticket=ticket)['documents']
        except NotFoundError:
            raise
        except ServiceError:
            return
        if documents:
            raise ConflictError('This project still has documents. Remove them first.')
