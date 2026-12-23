"""Which Onshape part each GPRO part is: reading, making and forgetting the link.

Never calls Onshape, and knows nothing of how a part is uploaded
(onshape_export_service.py) or imported (onshape_service.py).
"""
from typing import Dict, List, Optional

from sqlalchemy.orm import joinedload

from web.extensions import db
from web.models import OnshapeLink, Part
from web.services.errors import NotFoundError
from web.services.part_service import PartService


class OnshapeLinkService:

    @staticmethod
    def get(part_id: str) -> Optional[OnshapeLink]:
        return PartService.require(part_id).onshape_link

    @staticmethod
    def get_all() -> List[OnshapeLink]:
        return OnshapeLink.query.options(joinedload(OnshapeLink.part)).all()

    @staticmethod
    def in_document(document_id: str) -> List[Part]:
        """The GPRO parts linked to anything in an Onshape document, by name."""
        return Part.query.join(OnshapeLink).filter(
            OnshapeLink.document_id == document_id).order_by(db.func.lower(Part.name)).all()

    @staticmethod
    def with_gpro_parts(entries: List[Dict]) -> List[Dict]:
        """Entries of the Onshape library, each with the GPRO parts linked to it ('gpro_parts')."""
        linked = {}
        for link in OnshapeLink.query.filter(
                OnshapeLink.document_id.in_({entry['document_id'] for entry in entries})):
            linked.setdefault((link.element_id, link.onshape_part_id), []).append(link.part)
        return [{**entry, 'gpro_parts': linked.get((entry['element_id'], entry['part_id']), [])}
                for entry in entries]

    @staticmethod
    def with_documents_parts(documents: List[Dict]) -> List[Dict]:
        """Documents of the Onshape library, each with the GPRO parts linked to anything in
        it ('gpro_parts'), and the one it 'opens': set if that is all the document holds."""
        linked = {}
        for link in OnshapeLink.query.options(joinedload(OnshapeLink.part)).filter(
                OnshapeLink.document_id.in_({document['id'] for document in documents})):
            linked.setdefault(link.document_id, []).append(link)
        found = []
        for document in documents:
            links = linked.get(document['id'], [])
            only = len(links) == 1 and document['only_part'] == (
                links[0].element_id, links[0].onshape_part_id)
            found.append({**document, 'gpro_parts': [link.part for link in links],
                          'opens': links[0].part if only else None})
        return found

    @staticmethod
    def link_import(part_id: str, entry: Dict, linked_by: Optional[str] = None) -> OnshapeLink:
        """Link a part just made from an entry of the Onshape library. One Onshape part
        may be imported more than once, and each GPRO part is linked to it."""
        part = PartService.require(part_id)
        link = OnshapeLink(
            part_id=part.id, made_in='onshape', document_id=entry['document_id'],
            workspace_id=entry['workspace_id'], element_id=entry['element_id'],
            onshape_part_id=entry['part_id'], microversion=entry.get('version'),
            part_version=part.version, linked_by=linked_by)
        db.session.add(link)
        db.session.commit()
        return link

    @staticmethod
    def unlink(part_id: str) -> None:
        """Forget which Onshape part this is. Nothing in Onshape is touched."""
        link = OnshapeLinkService.get(part_id)
        if not link:
            raise NotFoundError('Onshape link')
        db.session.delete(link)
        db.session.commit()

    @staticmethod
    def describe(link: OnshapeLink) -> str:
        """Why a part with this link can't be uploaded."""
        if link.finished:
            return f'This part is already in Onshape: {link.url}'
        left = f'delete what it left ({link.url}) and ' if link.url else ''
        return ('An upload of this part was started and has not finished. If it is not still '
                f'running, {left}unlink the part.')
