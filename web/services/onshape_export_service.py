"""Sending a part to Onshape, and sending it again when it changes.

The one doorway to ``onshape_export``, which is otherwise walled off from GPRO
(tests/onshape_export/test_wall.py). That package is only imported when it is
used, so a fault in it can't stop GPRO from starting.
"""
import copy
import logging
import threading
from datetime import UTC, datetime
from typing import Dict, List, Optional

from sqlalchemy.exc import IntegrityError

from web.extensions import db
from web.models import OnshapeLink, Part
from web.services.errors import ConflictError, InvalidError, ServiceError
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import TEAM_ID, OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_usage import OnshapeUsage
from web.services.operation_service import OperationService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService
from web.services.tube_service import TubeService


logger = logging.getLogger(__name__)

# How a part stands with Onshape
NOT_SENT, UNFINISHED, IMPORTED, CURRENT, CHANGED, UNKNOWN = (
    'not_sent', 'unfinished', 'imported', 'current', 'changed', 'unknown')

# Stands for what someone may have changed in a part sent before GPRO kept what it sent
UNSEEN = 'changes GPRO cannot see'

_updating = threading.Lock()
_compared = {}              # What comparing a part with what was sent found, until either changes
MOST_COMPARED = 500


class OnshapeExportService:

    @staticmethod
    def check(part_id: str) -> Dict:
        """Whether a part can go to Onshape, everything in its way, and its link."""
        from onshape_export import sender

        part = PartService.require(part_id)
        problems, features, *_ = OnshapeExportService._export(part)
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
        from onshape_export.changes import as_sent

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
        exported = OnshapeExportService._export(part)
        problems, features = exported.problems, exported.features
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
            ids = sender.send_features(tab, features)
            made = sender.find_part(tab)
            link.onshape_part_id, link.microversion = made['partId'], made['microversionId']
            link.part_version, link.sent_at = version, datetime.now(UTC)
            link.sent = as_sent(features, ids, exported.keys, exported.origin)
            db.session.commit()
        except Exception as error:
            db.session.rollback()
            db.session.delete(link)
            db.session.commit()
            if left and isinstance(error, ServiceError):
                raise ConflictError(
                    f'{error.message} The upload stopped part-way. Delete this unfinished {left}')
            raise
        try:
            sender.name_part(tab, made['partId'], name)
            link.sent_name = made['name'] = name
            db.session.commit()
        except ServiceError as error:   # The part is there, only without its name: an update names it
            logger.warning('Could not name a part in Onshape: %s', error.message)
        if new_document:
            OnshapeLibrary.add_document(
                document.document_id, document.workspace_id, new_document['name'],
                new_document['folder_id'])
        OnshapeLibrary.add_part(document.document_id, name, made, bool(new_document))
        return link

    # --- Sending it again ---

    @staticmethod
    def with_state(link: Optional[OnshapeLink]) -> Optional[OnshapeLink]:
        """The link, with ``state`` (one of those above) and ``changes`` (in words) set on it.
        Never calls Onshape, and never fails: a page about a part mustn't depend on this."""
        if link:
            try:
                link.state, link.changes = OnshapeExportService._state(link)
            except Exception:
                logger.exception('Could not compare a part with what was sent to Onshape')
                link.state, link.changes = UNKNOWN, []
        return link

    @staticmethod
    def refusals(part: Part, jobs: List) -> List[str]:
        """Why Onshape would refuse a part as it is being edited: ``jobs`` may not be saved. It
        may be fine to cut all the same. Never fails."""
        try:
            return [problem.message for problem in OnshapeExportService._export(part, True, jobs).problems
                    if problem.severity == 'error']
        except Exception:
            logger.exception('Could not check a part against what Onshape takes')
            return []

    @staticmethod
    def states() -> Dict[str, str]:
        """How every part that is linked stands, by part id."""
        return {link.part_id: OnshapeExportService.with_state(link).state
                for link in OnshapeLinkService.get_all()}

    @staticmethod
    def _state(link: OnshapeLink):
        if not link.finished:
            return UNFINISHED, []
        if link.made_in == 'onshape':
            return IMPORTED, []
        if not link.sent:       # Uploaded before what was sent was kept
            return (UNKNOWN if link.changed_in_gpro else CURRENT), []
        part = link.part
        renamed = [] if link.sent_name == part.name else ['name']
        if not link.changed_in_gpro:
            return (CHANGED if renamed else CURRENT), renamed
        key = part.id, part.version, link.sent_at
        if key not in _compared:
            if len(_compared) >= MOST_COMPARED:
                _compared.clear()
            update = OnshapeExportService._export_update(part, link.sent).update
            # Blocked: something was changed, and Onshape won't have it as it is
            _compared[key] = update.said if update and update.changes else None if update else ['not finished']
        said = _compared[key]
        return (CURRENT, []) if said is None and not renamed else (CHANGED, [*(said or []), *renamed])

    @staticmethod
    def check_update(part_id: str) -> Dict:
        """What sending a part again would change, what is in its way, and the calls it takes.
        Doesn't call Onshape, so it doesn't know what someone has done there."""
        part = PartService.require(part_id)
        link = OnshapeExportService._updatable(part)
        exported = OnshapeExportService._export(part, linked=True)
        problems, blocked = exported.problems, exported.features is None
        update = (OnshapeExportService._export_update(part, link.sent).update
                  if link.sent and not blocked else None)
        naming = 0 if link.sent_name == part.name else 2
        return {
            'part_id': part.id, 'can_update': not blocked,
            'problems': [problem._asdict() for problem in problems],
            # Not known if what was sent wasn't kept, until it is read. Then it is at most all of it
            'calls': None if blocked or not update else 1 + len(update.changes) + naming,
            'most_calls': None if blocked else (
                1 + (len(update.changes) if update else len(exported.features)) + naming),
            'warnings': [] if blocked else OnshapeExportService._warnings(update),
            'link': OnshapeExportService.with_state(link)}

    @staticmethod
    def _warnings(update) -> List[str]:
        """What could go wrong for someone in Onshape. ``update`` is None if it isn't known yet."""
        if not update:
            return ['This part was sent before GPRO kept track of changes. If someone has changed it by hand in '
                    'Onshape, GPRO cannot tell, and updating undoes that.']
        found = []
        if any('removed' in text for text in update.said):
            found.append('Something is removed. A mate in an assembly that holds on to it will show an error.')
        if any(change.action == 'delete' for change in update.changes):
            found.append('A sketch and cut GPRO made are deleted. Anything someone built on them in Onshape will '
                         'show an error.')
        return found

    @staticmethod
    def update(part_id: str, overwrite: Optional[List[str]] = None,
               most_calls: Optional[int] = None) -> Dict:
        """
        Change a part that is in Onshape already so that it matches GPRO: the same tab and the
        same part, so assemblies that use it follow.

        Args:
            overwrite: Features GPRO made that someone has changed in Onshape, and whose changes
                may be undone, by name: what 'edited' gave when the update was refused
            most_calls: Stop if it turns out to need more than this. No limit if left out

        Returns:
            'updated', the 'link', and 'edited': features changed in Onshape since, which stop
            the update unless all are in ``overwrite``. UNSEEN is among them if GPRO can't
            tell. Features a person added are always left alone

        Raises:
            InvalidError: If a guard blocks the part, or it isn't one GPRO made in Onshape
            ConflictError: If it would go over today's limit on Onshape calls, or Onshape refuses.
                Changes already made are kept track of, so updating again carries on
        """
        from onshape_export import sender
        from onshape_export.changes import adopt, edited

        part = PartService.require(part_id)
        link = OnshapeExportService._updatable(part)
        if not _updating.acquire(timeout=1):
            raise ConflictError('GPRO is already updating a part in Onshape. Try again in a minute.')
        try:
            exported = OnshapeExportService._export(part, linked=True)
            if exported.features is None:
                raise InvalidError('This part can\'t go to Onshape as it is. ' + ' '.join(
                    problem.message for problem in exported.problems if problem.severity == 'error'))
            version, name = part.version, part.name
            tab = sender.Tab(link.document_id, link.workspace_id, link.element_id)
            naming = 0 if link.sent_name == name else 2
            sent = copy.deepcopy(link.sent)
            overwrite = set(overwrite or ())
            if not sent and UNSEEN not in overwrite:
                return {'updated': False, 'edited': [UNSEEN], 'link': OnshapeExportService.with_state(link)}
            if sent and not naming and not OnshapeExportService._export_update(part, sent).update.changes:
                return {'updated': False, 'edited': [], 'link': OnshapeExportService.with_state(link)}
            OnshapeUsage.about(name)
            OnshapeUsage.require(OnshapeExportService.check_update(part_id)['calls'] or 2)

            read = sender.read_features(tab)
            if sent:
                names = edited(sent, read)
                if set(names) - overwrite:
                    return {'updated': False, 'edited': names, 'link': OnshapeExportService.with_state(link)}
                # What is there now is what has to be changed
                now = {feature['featureId']: feature for feature in read['features']}
                sent['features'] = [{**kept, 'feature': now[kept['id']]} if kept['feature']['name'] in names
                                    else kept for kept in sent['features'] if kept['id'] in now]
            else:
                sent = adopt(read, [feature['feature']['name'] for feature in exported.features])
                if not sent:
                    raise ConflictError("GPRO doesn't recognise what is in this part's tab in Onshape. "
                                        f'Unlink the part and upload it again. {link.url}')
            update = OnshapeExportService._export_update(part, sent).update
            needed = len(update.changes) + naming
            OnshapeUsage.require(needed)
            if most_calls is not None and 1 + needed > most_calls:
                raise ConflictError(f'Not updated. It needs {1 + needed} Onshape calls, not {most_calls}; looking '
                                    'has used 1 of them.')

            # Kept after every call, so that if one fails GPRO still knows what is there
            keys = {**sent['keys'], **update.sent['keys']}
            progress = {**sent, 'keys': keys, 'next': update.sent['next']}

            def done(change, feature_id):
                rest = [f for f in progress['features'] if f['id'] != feature_id and f['id'] != change.id]
                made = [] if change.action == 'delete' else [
                    {'id': feature_id or change.id, 'feature': change.feature['feature']}]
                progress['features'] = rest + made
                link.sent = copy.deepcopy(progress)
                db.session.commit()
            ids = {f['feature']['name']: f['id'] for f in update.sent['features'] if f['id']}
            sender.change_features(tab, update.changes, ids, done)

            ids = {f['feature']['name']: f['id'] for f in progress['features']}
            link.sent = {**update.sent, 'features': [
                {'id': ids[f['feature']['name']], 'feature': f['feature']} for f in update.sent['features']]}
            link.part_version, link.sent_at = version, datetime.now(UTC)
            db.session.commit()
            OnshapeClient.forget(link.document_id)      # Geometry read before is out of date
            if naming:
                sender.name_part(tab, link.onshape_part_id, name)
                sender.name_tab(tab, name)
                link.sent_name = name
                db.session.commit()
                OnshapeLibrary.rename_tab(link.document_id, link.element_id, name)
            return {'updated': True, 'edited': [], 'link': OnshapeExportService.with_state(link)}
        finally:
            _updating.release()

    @staticmethod
    def _updatable(part: Part) -> OnshapeLink:
        link = part.onshape_link
        if not link or not link.finished:
            raise InvalidError('This part has not been uploaded to Onshape. Upload it first.')
        if link.made_in == 'onshape':
            raise InvalidError('This part was imported from Onshape, so it is changed there, not from GPRO.')
        return link

    # --- The part, through the exporter ---

    @staticmethod
    def _as_data(part: Part, jobs: Optional[List] = None) -> Dict:
        """The part, its material and the tools as plain data."""
        material = part.material
        plain: List[Dict] = [{
            'id': job.id, 'name': job.name, 'job_type': job.job_type, 'tool_id': job.tool_id,
            'tube_side': job.tube_side,
            'operations': OperationService.arcs_by_radius(OperationService.copy(job.operations or [])),
        } for job in (part.jobs if jobs is None else jobs)]
        return {
            'part': {'id': part.id, 'name': part.name, 'jobs': plain, 'working_length': part.working_length,
                     'tube_sides': TubeService.sides(part)},
            'material': {'display_name': material.display_name, 'form': material.form,
                         'thickness': material.thickness, 'outer_width': material.outer_width,
                         'outer_height': material.outer_height,
                         'wall_thickness': material.wall_thickness} if material else None,
            'tools': [{'id': tool.id, 'size': tool.size, 'size_unit': tool.size_unit}
                      for tool in SettingsService.get_all_tools()]}

    @staticmethod
    def _export(part: Part, linked: bool = False, jobs: Optional[List] = None):
        """The part through the guards, as an Export. ``linked``: it may be in Onshape already."""
        from onshape_export import export_part

        return export_part(**OnshapeExportService._as_data(part, jobs), linked_to=(
            OnshapeLinkService.describe(part.onshape_link) if part.onshape_link and not linked else None))

    @staticmethod
    def _export_update(part: Part, sent: Dict):
        from onshape_export import export_update

        return export_update(**OnshapeExportService._as_data(part), sent=sent)
