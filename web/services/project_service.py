"""Project management service: what a season's parts are filed under."""
from datetime import UTC, datetime
from typing import Dict, List, Optional

from web.extensions import db
from web.models import BoughtItem, OnshapeLink, Part, PrintedPart, Project, ProjectLink, Season
from web.services import web_links
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.onshape_library import OnshapeLibrary
from web.services.settings_service import SettingsService


class ProjectService:
    """Service for managing projects, and which one each part is in."""

    @staticmethod
    def get_all(season_id: Optional[int] = None) -> List[Project]:
        """One season's projects, or everyone's, the latest season first, then by name."""
        query = Project.query.join(Season)
        if season_id is not None:
            query = query.filter(Project.season_id == season_id)
        return query.order_by(Season.name.desc(), db.func.lower(Project.name)).all()

    @staticmethod
    def require(project_id: int) -> Project:
        """Get a project by id, or raise NotFoundError."""
        project = db.session.get(Project, project_id)
        if not project:
            raise NotFoundError('Project')
        return project

    @staticmethod
    def contents() -> Dict[int, Dict]:
        """By project id: 'cut_count', 'print_count', 'buy_count' and 'modified_at', the latest
        change to any of its parts. A project with nothing in it is left out."""
        found: Dict[int, Dict] = {}
        for key, model, date in (('cut_count', Part, Part.modified_at),
                                 ('print_count', PrintedPart, PrintedPart.model_from),
                                 ('buy_count', BoughtItem, BoughtItem.created_at)):
            for project_id, count, latest in db.session.query(
                    model.project_id, db.func.count(), db.func.max(date)).group_by(model.project_id):
                here = found.setdefault(project_id, {'cut_count': 0, 'print_count': 0, 'buy_count': 0,
                                                     'modified_at': None})
                here[key] = count
                here['modified_at'] = max(filter(None, (here['modified_at'], latest)), default=None)
        return found

    @staticmethod
    def create(name: str, season_id: Optional[int] = None) -> Project:
        """Add a project to a season: the current one by default."""
        if season_id is None:
            season = SettingsService.get_current_season()
            if not season:
                raise InvalidError('There is no current season. Create a season first.')
            season_id = season.id
        ProjectService._check(name, season_id)
        project = Project(name=name.strip(), season_id=season_id)
        db.session.add(project)
        db.session.commit()
        return project

    @staticmethod
    def update(project_id: int, data: Dict) -> Project:
        """
        Change the fields of a project that are in ``data``: name, season_id (everything in it goes
        too), description, links (all of them: url, and maybe name and note, each) and counting.
        """
        project = ProjectService.require(project_id)
        name, season_id = data.get('name', project.name), data.get('season_id', project.season_id)
        ProjectService._check(name, season_id, project)
        project.name, project.season_id = name.strip(), season_id
        if 'description' in data:
            project.description = data['description'].strip()
        if 'links' in data:
            project.links = [
                ProjectLink(position=position, url=web_links.check(link['url']), note=link.get('note', '').strip(),
                            name=link.get('name', '').strip() or web_links.site(link['url']))
                for position, link in enumerate(data['links'])]
        if data.get('counting') is False:
            project.counting_since = None
        elif data.get('counting'):
            ProjectService.start_counting(project)
        db.session.commit()
        return project

    @staticmethod
    def start_counting(project: Project) -> None:
        """Count a project's parts from now on, if it isn't already. Doesn't commit."""
        if not project.counting_since:
            project.counting_since = datetime.now(UTC).replace(tzinfo=None)     # as the database gives it back

    @staticmethod
    def delete(project_id: int) -> None:
        """Delete a project, if nothing is in it."""
        project = ProjectService.require(project_id)
        if project_id in ProjectService.contents():
            raise ConflictError(f"'{project.name}' still has parts in it. Move or delete them first.")
        db.session.delete(project)
        db.session.commit()

    @staticmethod
    def for_restored(project_id: Optional[int], season_id: Optional[int]) -> Project:
        """The project a deleted part goes back into: its own, or one called Restored if that has
        gone. ``season_id`` is for parts deleted before there were projects."""
        project = db.session.get(Project, project_id) if project_id is not None else None
        if project:
            return project
        season = ((SettingsService.get_season(season_id) if season_id is not None else None)
                  or SettingsService.get_current_season())
        if not season:
            raise InvalidError('There is no current season. Create a season first.')
        return (ProjectService._named('Restored', season.id)
                or ProjectService.create('Restored', season.id))

    @staticmethod
    def suggest(onshape_id: str, mentor: bool = False) -> Dict:
        """
        Where to file an Onshape part, going by its document and its folder of tabs. Free.

        Returns:
            'project_id': the current season's project that has parts from the same document, or
            else the one with the document's name, or None; and 'category': the folder's name, or ''
        """
        entry = OnshapeLibrary.part(onshape_id, mentor)
        folder = entry.get('tab_folder') or ''
        category = SettingsService.find_category(folder) if folder else None
        season = SettingsService.get_current_season()
        project = None
        if season:
            here = Project.query.filter_by(season_id=season.id)
            document = entry['document_id']
            project = (here.join(PrintedPart, PrintedPart.project_id == Project.id)
                       .filter(PrintedPart.document_id == document).first()
                       or here.join(Part, Part.project_id == Project.id)
                       .join(OnshapeLink, OnshapeLink.part_id == Part.id)
                       .filter(OnshapeLink.document_id == document).first()
                       or ProjectService._named(entry['document'], season.id))
        return {'project_id': project.id if project else None,
                'category': category.name if category else folder}

    @staticmethod
    def _named(name: str, season_id: int) -> Optional[Project]:
        """A season's project with this name, ignoring case."""
        return Project.query.filter(
            Project.season_id == season_id,
            db.func.lower(Project.name) == name.strip().lower()).first()

    @staticmethod
    def _check(name: str, season_id: int, project: Optional[Project] = None) -> None:
        """Raise unless a project (``project``, or a new one) can have this name and season."""
        season = SettingsService.get_season(season_id)
        if not season:
            raise NotFoundError('Season')
        if not name.strip():
            raise InvalidError('A project needs a name.')
        existing = ProjectService._named(name, season_id)
        if existing and existing is not project:
            raise ConflictError(f"{season.name} already has a project named '{existing.name}'")
