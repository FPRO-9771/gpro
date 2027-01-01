"""Part management service."""
from datetime import datetime, UTC
from typing import Dict, Iterable, List, Optional

from sqlalchemy.orm.attributes import flag_modified

from src.constants import MATERIAL_FORM_TUBE, TUBE_AXIS_Y
from web.extensions import db
from web.models import (
    BoughtItem, BuildChange, Category, DeletedPart, Job, Material, OnshapeLink, Part, PrintedPart, Project
)
from web.services.build_list_service import CUT, BuildListService
from web.services.errors import NotFoundError
from web.services.operation_service import OperationService
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService


class PartService:
    """Service for managing parts."""

    @staticmethod
    def get_all(season_id: Optional[int] = None,
                category_id: Optional[int] = None,
                project_id: Optional[int] = None) -> List[Part]:
        """
        Get the parts of one season, or of one project, ordered by category then name.

        Args:
            season_id: Season to list. Defaults to the current season.
            category_id: Only list parts in this category.
            project_id: Only list parts in this project, whatever its season.
        """
        query = Part.query.join(Category)
        if project_id is not None:
            query = query.filter(Part.project_id == project_id)
        elif season_id is None:
            season = SettingsService.get_current_season()
            if not season:
                return []
            season_id = season.id

        if project_id is None:
            query = query.join(Project).filter(Project.season_id == season_id)
        if category_id is not None:
            query = query.filter(Part.category_id == category_id)
        return query.order_by(db.func.lower(Category.name), db.func.lower(Part.name)).all()

    @staticmethod
    def get(part_id: str) -> Optional[Part]:
        """Get a single part by UUID."""
        return Part.query.get(part_id)

    @staticmethod
    def require(part_id: str) -> Part:
        """Get a single part by UUID, or raise NotFoundError."""
        part = Part.query.get(part_id)
        if not part:
            raise NotFoundError('Part')
        return part

    @staticmethod
    def touch(part: Part) -> None:
        """Record that a part, or one of its jobs, has changed."""
        part.version = (part.version or 0) + 1
        part.modified_at = datetime.now(UTC)

    @staticmethod
    def create(data: Dict) -> Part:
        """
        Create a new part with no jobs.

        ``category`` is a category name; it is created if there is none by
        that name.
        """
        PartService._check_material(data.get('material_id'))
        part = Part(
            name=data['name'],
            project=ProjectService.require(data['project_id']),
            category=SettingsService.get_or_create_category(data['category']),
            material_id=data.get('material_id'),
            working_length=data.get('working_length'),
            tube_axis=data.get('tube_axis') or TUBE_AXIS_Y
        )
        db.session.add(part)
        db.session.commit()
        return part

    @staticmethod
    def update(part_id: str, data: Dict) -> Part:
        """Update the fields of a part that are in ``data``."""
        part = PartService.require(part_id)
        if 'material_id' in data:
            PartService._check_material(data['material_id'])
            part.material_id = data['material_id']
        if 'name' in data:
            part.name = data['name']
        if 'project_id' in data:
            part.project = ProjectService.require(data['project_id'])
        if 'category' in data:
            part.category = SettingsService.get_or_create_category(data['category'])
        if 'working_length' in data:
            part.working_length = data['working_length']
        if 'tube_axis' in data:
            part.tube_axis = data['tube_axis']

        db.session.flush()
        db.session.refresh(part)  # The material, if it changed
        PartService.settle_sides(part)
        version = part.version
        PartService.touch(part)
        if not set(data) - {'name', 'project_id', 'category'}:
            BuildListService.refiled(part, version)
        db.session.commit()
        return part

    @staticmethod
    def move(part_ids: List[str], printed_part_ids: List[str], project_id: Optional[int] = None,
             category: Optional[str] = None, bought_item_ids: Iterable[str] = ()) -> int:
        """
        File parts, to cut and to 3D print, and things to buy somewhere else: all of them, or none if
        one is missing.

        Args:
            project_id: Project to move them to. Each stays in its own if None
            category: Name of the category to give them. Each keeps its own if None

        Returns:
            How many there were
        """
        project = ProjectService.require(project_id) if project_id is not None else None
        parts = [PartService.require(id) for id in dict.fromkeys(part_ids)]
        prints = [db.session.get(PrintedPart, id) for id in dict.fromkeys(printed_part_ids)]
        if None in prints:
            raise NotFoundError('Printed part')
        bought = [db.session.get(BoughtItem, id) for id in dict.fromkeys(bought_item_ids)]
        if None in bought:
            raise NotFoundError('Item to buy')
        named = SettingsService.get_or_create_category(category) if category else None
        if project:     # An order that isn't placed is for one project
            BuildListService.leave_carts([item for item in bought if item.project_id != project.id])
            if bought:
                ProjectService.start_counting(project)
        for part in parts + prints + bought:
            if project:
                part.project = project
            if named:
                part.category = named
        for part in parts:
            part.version += 1
            flag_modified(part, 'modified_at')      # Keeps its date: the part itself is the same
        # Last, as it saves the parts: saved again after that, they would get a new date
        for part in parts:
            BuildListService.refiled(part, part.version - 1)
        db.session.commit()
        return len(parts) + len(prints) + len(bought)

    @staticmethod
    def delete(part_id: str, deleted_by: Optional[str] = None, keep: bool = True) -> bool:
        """Delete a part and all of its jobs. A copy is kept, for ``restore``, unless
        ``keep`` is false. What is in Onshape stays there."""
        part = Part.query.get(part_id)
        if not part:
            return False

        def columns(record):
            """A row as JSON."""
            return {c.name: value.isoformat() if isinstance(value, datetime) else value
                    for c in record.__table__.columns for value in [getattr(record, c.name)]}
        if keep:
            link = part.onshape_link
            db.session.add(DeletedPart(id=part.id, name=part.name, deleted_by=deleted_by, data={
                'part': columns(part), 'jobs': [columns(job) for job in part.jobs],
                # An upload that never finished has nothing worth going back to
                'link': columns(link) if link and link.finished else None,
                'bin': [columns(change) for change in BuildChange.query.filter_by(part_id=part.id)]}))
        BuildListService.forget(CUT, part.id)
        db.session.delete(part)
        db.session.commit()
        return True

    @staticmethod
    def get_deleted() -> List[DeletedPart]:
        """Deleted parts that can be put back, the latest first."""
        return DeletedPart.query.order_by(DeletedPart.deleted_at.desc()).all()

    @staticmethod
    def restore(part_id: str) -> Part:
        """Put a deleted part back as it was, with its jobs, its link to Onshape and what
        was in its bin. What it used that has gone since (a tool, a material) is left blank."""
        kept = db.session.get(DeletedPart, part_id)
        if not kept:
            raise NotFoundError('Deleted part')

        def record(model, data):
            values = {}
            for column in model.__table__.columns:
                if column.name not in data:
                    continue    # Added since it was deleted: it gets its default
                value = data[column.name]
                if value is not None and isinstance(column.type, db.DateTime):
                    value = datetime.fromisoformat(value)
                for key in column.foreign_keys if value is not None else ():
                    if key.column.table.name in ('tool', 'material') and not db.session.query(
                            key.column).filter(key.column == value).first():
                        value = None
                values[column.name] = value
            return model(**values)
        data = kept.data
        part = record(Part, data['part'])
        part.project_id = ProjectService.for_restored(
            part.project_id, data['part'].get('season_id')).id
        if not db.session.get(Category, part.category_id):
            category = SettingsService.get_or_create_category('Restored')
            db.session.flush()
            part.category_id = category.id
        db.session.add(part)
        db.session.flush()
        db.session.add_all(record(Job, job) for job in data['jobs'])
        if data['link']:
            db.session.add(record(OnshapeLink, {**data['link'], 'id': None}))
        db.session.add_all(record(BuildChange, {**change, 'id': None}) for change in data.get('bin', []))
        db.session.delete(kept)
        db.session.commit()
        return part

    @staticmethod
    def duplicate(part_id: str, new_name: Optional[str] = None,
                  project_id: Optional[int] = None) -> Part:
        """
        Deep copy a part and its jobs.

        Args:
            new_name: Name for the copy. Defaults to "<name> (Copy)".
            project_id: Project for the copy. Defaults to the source's.
        """
        source = PartService.require(part_id)
        project = source.project if project_id is None else ProjectService.require(project_id)

        part = Part(
            name=new_name if new_name else f"{source.name} (Copy)",
            project=project,
            category_id=source.category_id,
            material_id=source.material_id,
            working_length=source.working_length,
            tube_axis=source.tube_axis,
            need=source.need,
            tube_sides=dict(source.tube_sides) if source.tube_sides else None
        )
        for job in source.jobs:
            part.jobs.append(PartService.copy_job(job))
        db.session.add(part)
        db.session.commit()
        return part

    @staticmethod
    def copy_job(source: Job, name: Optional[str] = None) -> Job:
        """A new, unsaved job with everything copied from ``source``."""
        return Job(
            name=name if name else source.name,
            position=source.position,
            job_type=source.job_type,
            tool_id=source.tool_id,
            operations=OperationService.copy(source.operations),
            tube_side=source.tube_side
        )

    @staticmethod
    def settle_sides(part: Part) -> None:
        """
        Keep a part's jobs and its tube sides in step. On a tube every job is
        on a side (side 1 unless it says), and a side with a job has its own
        cuts, whatever was decided about it before. Off a tube no job has a side.
        """
        is_tube = bool(part.material and part.material.form == MATERIAL_FORM_TUBE)
        for job in part.jobs:
            if not is_tube:
                job.tube_side = None
            elif job.tube_side is None:
                job.tube_side = 1
        used = {str(job.tube_side) for job in part.jobs}
        if part.tube_sides and used & set(part.tube_sides):
            part.tube_sides = {
                side: answer for side, answer in part.tube_sides.items() if side not in used}

    @staticmethod
    def _check_material(material_id: Optional[str]) -> None:
        if material_id is not None and not Material.query.get(material_id):
            raise NotFoundError('Material')
