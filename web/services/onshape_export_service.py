"""Uploading a part to Onshape.

The one doorway to ``onshape_export``, which is otherwise walled off from GPRO
(tests/onshape_export/test_wall.py). That package is only imported when it is
used, so a fault in it can't stop GPRO from starting.
"""
from typing import Dict, List, Optional

from sqlalchemy.exc import IntegrityError

from web.extensions import db
from web.models import OnshapeLink, Part
from web.services.errors import ConflictError, InvalidError, ServiceError
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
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
    def upload(part_id: str, document_id: str, mentor: bool = False,
               linked_by: Optional[str] = None) -> OnshapeLink:
        """
        Make a part in a new tab of one of the library's Onshape documents, and link the two.

        Raises:
            NotFoundError: If the document isn't in the library, or is hidden from this user
            InvalidError: If a guard blocks the part
            ConflictError: If it is already linked, or Onshape refuses. Then
                there is no link, so it can be tried again
        """
        from onshape_export import sender

        place = OnshapeLibrary.place(document_id, mentor)
        document = sender.Tab(place['id'], place['workspace_id'])
        part = PartService.require(part_id)
        if part.onshape_link:
            raise ConflictError(OnshapeLinkService.describe(part.onshape_link))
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
            linked_to=OnshapeLinkService.describe(part.onshape_link) if part.onshape_link else None)
