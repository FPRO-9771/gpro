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
from web.services.onshape_library import TEAM_ID, OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_usage import OnshapeUsage
from web.services.operation_service import OperationService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService
from web.services.tube_service import TubeService


class OnshapeExportService:

    @staticmethod
    def check(part_id: str) -> Dict:
        """Whether a part can go to Onshape, everything in its way, and its link."""
        from onshape_export import sender

        part = PartService.require(part_id)
        problems, features = OnshapeExportService._export(part)
        return {'part_id': part.id, 'can_upload': features is not None,
                'calls': None if features is None else sender.calls_needed(features, False),
                'problems': [problem._asdict() for problem in problems], 'link': part.onshape_link}

    @staticmethod
    def upload(part_id: str, document_id: Optional[str] = None, new_document: Optional[Dict] = None,
               mentor: bool = False, linked_by: Optional[str] = None) -> OnshapeLink:
        """
        Make a part in a new tab of an Onshape document, and link the two.

        Args:
            document_id: A document of the library to put it in, or else
            new_document: One to make for it: a 'name', and the 'folder_id' it goes in
                (None is the top)

        Raises:
            NotFoundError: If the document or folder isn't in the library, or is hidden from this user
            InvalidError: If a guard blocks the part
            ConflictError: If it is already linked, would go over today's limit on Onshape
                calls, or Onshape refuses. Then there is no link, so it can be tried again
        """
        from onshape_export import sender

        document = None
        if new_document:
            OnshapeLibrary.check_folder(new_document['folder_id'], mentor)
        else:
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

        OnshapeUsage.about(name)
        OnshapeUsage.require(sender.calls_needed(features, bool(new_document)))

        # Taken before Onshape is asked for anything: a second upload is refused from here on
        link = OnshapeLink(part_id=part_id, linked_by=linked_by)
        if document:
            link.document_id, link.workspace_id = document.document_id, document.workspace_id
        db.session.add(link)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ConflictError('This part is already being uploaded to Onshape.')

        left = None     # What to delete in Onshape if this fails now
        try:
            if not document:
                document = sender.create_document(
                    new_document['name'], TEAM_ID, new_document['folder_id'])
                left = f'document before trying again: {document.url}'
                link.document_id, link.workspace_id = document.document_id, document.workspace_id
                db.session.commit()
            tab = sender.create_tab(document, name)
            left = left or f'tab before trying again: {tab.url}'
            link.element_id = tab.element_id
            db.session.commit()
            sender.send_features(tab, features)
            made = sender.find_part(tab)
            link.onshape_part_id, link.microversion = made['partId'], made['microversionId']
            link.part_version = version
            db.session.commit()
        except Exception as error:
            db.session.rollback()
            db.session.delete(link)
            db.session.commit()
            if left and isinstance(error, ServiceError):
                raise ConflictError(
                    f'{error.message} The upload stopped part-way. Delete this unfinished {left}')
            raise
        if new_document:
            OnshapeLibrary.add_document(
                document.document_id, document.workspace_id, new_document['name'],
                new_document['folder_id'])
        OnshapeLibrary.add_part(document.document_id, name, made, bool(new_document))
        return link

    @staticmethod
    def _export(part: Part):
        """The part as plain data, through the guards: (problems, features or None)."""
        from onshape_export import export_part

        material = part.material
        jobs: List[Dict] = [{
            'id': job.id, 'name': job.name, 'job_type': job.job_type, 'tool_id': job.tool_id,
            'tube_side': job.tube_side,
            'operations': OperationService.arcs_by_radius(OperationService.copy(job.operations or [])),
        } for job in part.jobs]
        return export_part(
            {'id': part.id, 'name': part.name, 'jobs': jobs, 'working_length': part.working_length,
             'tube_sides': TubeService.sides(part)},
            {'display_name': material.display_name, 'form': material.form,
             'thickness': material.thickness, 'outer_width': material.outer_width,
             'outer_height': material.outer_height,
             'wall_thickness': material.wall_thickness} if material else None,
            [{'id': tool.id, 'size': tool.size, 'size_unit': tool.size_unit}
             for tool in SettingsService.get_all_tools()],
            linked_to=OnshapeLinkService.describe(part.onshape_link) if part.onshape_link else None)
