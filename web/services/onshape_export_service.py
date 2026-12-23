"""Uploading a part to Onshape, and the link that remembers it was.

The one doorway to ``onshape_export``, which is otherwise walled off from GPRO
(tests/onshape_export/test_wall.py). That package is only imported when it is
used, so a fault in it can't stop GPRO from starting.
"""
from typing import Dict, List, Optional

from sqlalchemy.exc import IntegrityError

from web.extensions import db
from web.models import OnshapeLink, Part
from web.services.errors import ConflictError, InvalidError, NotFoundError, ServiceError
from web.services.operation_service import OperationService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService


class OnshapeExportService:

    @staticmethod
    def check(part_id: str) -> Dict:
        """Whether a part can go to Onshape, everything in its way, and its link."""
        part = PartService.require(part_id)
        problems, features = OnshapeExportService._export(part)
        return {'part_id': part.id, 'can_upload': features is not None,
                'problems': [problem._asdict() for problem in problems], 'link': part.onshape_link}

    @staticmethod
    def upload(part_id: str, document_url: str, linked_by: Optional[str] = None) -> OnshapeLink:
        """
        Make a part in a new tab of an Onshape document, and link the two.

        Raises:
            InvalidError: If a guard blocks the part, or the link isn't to a document
            ConflictError: If it is already linked, or Onshape refuses. Then
                there is no link, so it can be tried again
        """
        from onshape_export import sender

        document = sender.Tab.from_url(document_url)
        part = PartService.require(part_id)
        if part.onshape_link:
            raise ConflictError(OnshapeExportService._already(part.onshape_link))
        version = part.version
        name = part.name
        problems, features = OnshapeExportService._export(part)
        if features is None:
            raise InvalidError('This part can\'t go to Onshape yet. ' + ' '.join(
                problem.message for problem in problems if problem.severity == 'error'))

        # Taken before Onshape is asked for anything: a second upload is refused from here on
        link = OnshapeLink(part_id=part_id, document_id=document.document_id,
                           workspace_id=document.workspace_id, linked_by=linked_by)
        db.session.add(link)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ConflictError('This part is already being uploaded to Onshape.')

        try:
            tab = sender.create_tab(document, name)
            link.element_id = tab.element_id
            db.session.commit()
            sender.send_features(tab, features)
            link.onshape_part_id, link.microversion = sender.find_part(tab)
        except Exception as error:
            left = link.url if link.element_id else None
            db.session.rollback()
            db.session.delete(link)
            db.session.commit()
            if left and isinstance(error, ServiceError):
                raise ConflictError(f'{error.message} The upload stopped part-way. Delete this '
                                    f'unfinished tab before trying again: {left}')
            raise
        link.part_version = version
        db.session.commit()
        return link

    @staticmethod
    def unlink(part_id: str) -> None:
        """Forget which Onshape part this is. Nothing in Onshape is touched."""
        link = PartService.require(part_id).onshape_link
        if not link:
            raise NotFoundError('Onshape link')
        db.session.delete(link)
        db.session.commit()

    @staticmethod
    def _already(link: OnshapeLink) -> str:
        if link.finished:
            return f'This part is already in Onshape: {link.url}'
        return ('An upload of this part was started and has not finished. If it is not still '
                f'running, delete what it left ({link.url}) and unlink the part.')

    @staticmethod
    def _export(part: Part):
        """The part as plain data, through the guards: (problems, features or None)."""
        from onshape_export import export_part

        material = part.material
        jobs: List[Dict] = [{
            'id': job.id, 'name': job.name, 'job_type': job.job_type, 'tool_id': job.tool_id,
            'operations': OperationService.arcs_by_radius(OperationService.copy(job.operations or [])),
        } for job in part.jobs]
        return export_part(
            {'id': part.id, 'name': part.name, 'jobs': jobs},
            {'display_name': material.display_name, 'form': material.form,
             'thickness': material.thickness} if material else None,
            [{'id': tool.id, 'size': tool.size, 'size_unit': tool.size_unit}
             for tool in SettingsService.get_all_tools()],
            linked_to=OnshapeExportService._already(part.onshape_link) if part.onshape_link else None)
