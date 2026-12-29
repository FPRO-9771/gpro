"""Part management service."""
from datetime import datetime, UTC
from typing import Dict, List, Optional

from src.constants import MATERIAL_FORM_TUBE, TUBE_AXIS_Y
from web.extensions import db
from web.models import Category, DeletedPart, Job, Material, OnshapeLink, Part
from web.services.errors import InvalidError, NotFoundError
from web.services.operation_service import OperationService
from web.services.settings_service import SettingsService


class PartService:
    """Service for managing parts."""

    @staticmethod
    def get_all(season_id: Optional[int] = None,
                category_id: Optional[int] = None) -> List[Part]:
        """
        Get the parts of one season, ordered by category then name.

        Args:
            season_id: Season to list. Defaults to the current season.
            category_id: Only list parts in this category.
        """
        if season_id is None:
            season = SettingsService.get_current_season()
            if not season:
                return []
            season_id = season.id

        query = Part.query.join(Category).filter(Part.season_id == season_id)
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
        that name. ``season_id`` defaults to the current season.
        """
        PartService._check_material(data.get('material_id'))
        part = Part(
            name=data['name'],
            season_id=PartService._season_id(data.get('season_id')),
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
        if data.get('season_id') is not None:
            part.season_id = PartService._season_id(data['season_id'])
        if 'category' in data:
            part.category = SettingsService.get_or_create_category(data['category'])
        if 'working_length' in data:
            part.working_length = data['working_length']
        if 'tube_axis' in data:
            part.tube_axis = data['tube_axis']

        db.session.flush()
        db.session.refresh(part)  # The material, if it changed
        PartService.settle_sides(part)
        PartService.touch(part)
        db.session.commit()
        return part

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
                'link': columns(link) if link and link.finished else None}))
        db.session.delete(part)
        db.session.commit()
        return True

    @staticmethod
    def get_deleted() -> List[DeletedPart]:
        """Deleted parts that can be put back, the latest first."""
        return DeletedPart.query.order_by(DeletedPart.deleted_at.desc()).all()

    @staticmethod
    def restore(part_id: str) -> Part:
        """Put a deleted part back as it was, with its jobs and its link to Onshape. What it
        used that has gone since (a tool, a material) is left blank."""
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
        if not SettingsService.get_season(part.season_id):
            part.season_id = PartService._season_id(None)
        if not db.session.get(Category, part.category_id):
            category = SettingsService.get_or_create_category('Restored')
            db.session.flush()
            part.category_id = category.id
        db.session.add(part)
        db.session.flush()
        db.session.add_all(record(Job, job) for job in data['jobs'])
        if data['link']:
            db.session.add(record(OnshapeLink, {**data['link'], 'id': None}))
        db.session.delete(kept)
        db.session.commit()
        return part

    @staticmethod
    def duplicate(part_id: str, new_name: Optional[str] = None,
                  season_id: Optional[int] = None) -> Part:
        """
        Deep copy a part and its jobs.

        Args:
            new_name: Name for the copy. Defaults to "<name> (Copy)".
            season_id: Season for the copy. Defaults to the source's season.
        """
        source = PartService.require(part_id)
        if season_id is not None and not SettingsService.get_season(season_id):
            raise NotFoundError('Season')

        part = Part(
            name=new_name if new_name else f"{source.name} (Copy)",
            season_id=season_id if season_id is not None else source.season_id,
            category_id=source.category_id,
            material_id=source.material_id,
            working_length=source.working_length,
            tube_axis=source.tube_axis,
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
    def _season_id(season_id: Optional[int]) -> int:
        """The season a new part goes into: the one asked for, or the current one."""
        if season_id is None:
            season = SettingsService.get_current_season()
            if not season:
                raise InvalidError('There is no current season. Create a season first.')
            return season.id
        if not SettingsService.get_season(season_id):
            raise NotFoundError('Season')
        return season_id

    @staticmethod
    def _check_material(material_id: Optional[str]) -> None:
        if material_id is not None and not Material.query.get(material_id):
            raise NotFoundError('Material')
