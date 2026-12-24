"""Part ops: seasons, categories and parts (list, read, create, edit, duplicate, delete)."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field, model_validator

from web.ops.core import (
    NoInput, OpContext, OpInput, OpKind, OpNotFound, OpOutput, op, require
)
from web.ops.jobs import Job
from web.models import Part as PartModel
from web.services.part_service import PartService
from web.services.settings_service import SettingsService
from web.services.tube_service import TubeService


# --- Shapes ---

class Season(OpOutput):
    id: int
    name: str


class SeasonList(OpOutput):
    seasons: List[Season]
    current_season_id: Optional[int] = None


class Category(OpOutput):
    id: int
    name: str


class CategoryList(OpOutput):
    categories: List[Category]


class PartSummary(OpOutput):
    """A part without its jobs."""
    id: str
    name: str
    season: Season
    category: Category
    material_id: Optional[str] = None
    working_length: Optional[float] = None
    version: int
    job_count: int
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None


class TubeSide(OpOutput):
    """One side of a tube. ``answer`` is 'cuts' (it has jobs), 'none' (no
    cuts), 'same' (the opposite side's cuts, mirrored) or null: not decided."""
    side: int
    width: float
    opposite: int
    job_count: int
    answer: Optional[str] = None


class Part(PartSummary):
    jobs: List[Job]
    tube_sides: List[TubeSide] = Field(default_factory=list)

    @model_validator(mode='before')
    @classmethod
    def _sides(cls, part):
        # From a database part, the four sides are worked out, not read
        if isinstance(part, PartModel):
            return {**{name: getattr(part, name) for name in PartSummary.model_fields},
                    'jobs': part.jobs, 'tube_sides': TubeService.sides(part)}
        return part


class PartList(OpOutput):
    parts: List[PartSummary]


class PartDeleted(OpOutput):
    part_id: str
    deleted: bool = True


class PartRef(OpInput):
    part_id: str = Field(description='Part id (UUID).')


class SeasonRef(OpInput):
    season_id: int = Field(description='Season id from list_seasons.')


class CreateSeasonInput(OpInput):
    name: str = Field(min_length=1, max_length=50, description='Season name, e.g. "2027".')


class RenameCategoryInput(OpInput):
    category_id: int = Field(description='Category id from list_categories.')
    name: str = Field(min_length=1, max_length=100, description='New name for the category.')


class ListPartsInput(OpInput):
    season_id: Optional[int] = Field(
        default=None,
        description='Season id from list_seasons. Leave out for the current season.')
    category_id: Optional[int] = Field(
        default=None, description='Only list parts in this category (id from list_categories).')


class CreatePartInput(OpInput):
    name: str = Field(min_length=1, max_length=200, description='Part name.')
    category: str = Field(
        min_length=1, max_length=100,
        description='Name of the robot subsystem the part belongs to, e.g. "Shooter". '
                    'An existing category is matched ignoring case; a new name '
                    'creates the category.')
    material_id: Optional[str] = Field(
        default=None, description='Material id from list_materials: the stock the part is made from.')
    season_id: Optional[int] = Field(
        default=None,
        description='Season id from list_seasons. Leave out for the current season.')
    working_length: Optional[float] = Field(
        default=None, gt=0, description='Tube stock only: length of the piece, in inches.')


class UpdatePartInput(OpInput):
    """Only the fields that are sent are changed."""
    part_id: str = Field(description='Part id (UUID).')
    name: str = Field(default=None, min_length=1, max_length=200, description='New part name.')
    category: str = Field(
        default=None, min_length=1, max_length=100,
        description='Name of the category to move the part to. A new name creates the category.')
    material_id: Optional[str] = Field(
        default=None, description='Material id from list_materials, or null for none.')
    working_length: Optional[float] = Field(
        default=None, gt=0,
        description='Tube stock only: length of the piece in inches, or null to clear.')


class SetTubeSideInput(OpInput):
    part_id: str = Field(description='Part id (UUID).')
    side: int = Field(ge=1, le=4, description='The side, 1 to 4.')
    answer: Optional[Literal['none', 'same']] = Field(
        default=None,
        description="'none' (no cuts), 'same' (as the opposite side, mirrored) or "
                    'null to leave it undecided.')


class CutOffTubeInput(OpInput):
    part_id: str = Field(description='Part id (UUID).')
    x: float = Field(gt=0, description='Where to cut, in inches from the end on the stop.')
    keep: Literal['start', 'end'] = Field(
        description="The piece that is wanted: 'start' (from the stop to x) or 'end' "
                    "(from x on). The tool's width comes off the other piece.")
    tool_id: Optional[int] = Field(
        default=None,
        description='End mill, from list_tools, for cut jobs that have to be added. '
                    "Leave out to use the end mill of the part's first cut job.")


class DuplicatePartInput(OpInput):
    part_id: str = Field(description='Id of the part to copy.')
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200,
        description='Name for the copy. Defaults to "<name> (Copy)".')
    season_id: Optional[int] = Field(
        default=None,
        description='Season id for the copy, to reuse a part from another season. '
                    "Leave out to keep the original's season.")


# --- Season and category ops ---

@op(
    name='list_seasons',
    description='List the competition seasons parts are filed under, and which '
                'one is current (where new parts go).',
    kind=OpKind.READ,
    input=NoInput,
    output=SeasonList,
)
def list_seasons(params: NoInput, ctx: OpContext):
    current = SettingsService.get_current_season()
    return {
        'seasons': SettingsService.get_seasons(),
        'current_season_id': current.id if current else None,
    }


@op(
    name='create_season',
    description='Add a competition season. Use set_current_season to make it the current one.',
    kind=OpKind.WRITE,
    input=CreateSeasonInput,
    output=Season,
)
def create_season(params: CreateSeasonInput, ctx: OpContext):
    return SettingsService.create_season(params.name)


@op(
    name='set_current_season',
    description='Choose the current season: the one new parts go into and the '
                'part list shows by default.',
    kind=OpKind.WRITE,
    input=SeasonRef,
    output=Season,
)
def set_current_season(params: SeasonRef, ctx: OpContext):
    return SettingsService.set_current_season(params.season_id)


@op(
    name='list_categories',
    description='List the categories (robot subsystems) parts are grouped by. '
                'Categories are shared by every season.',
    kind=OpKind.READ,
    input=NoInput,
    output=CategoryList,
)
def list_categories(params: NoInput, ctx: OpContext):
    return {'categories': SettingsService.get_categories()}


@op(
    name='rename_category',
    description='Rename a category, for every part in it in every season.',
    kind=OpKind.WRITE,
    input=RenameCategoryInput,
    output=Category,
)
def rename_category(params: RenameCategoryInput, ctx: OpContext):
    return SettingsService.rename_category(params.category_id, params.name)


# --- Part ops ---

@op(
    name='list_parts',
    description='List the parts of one season (the current one by default), '
                'ordered by category then name. Jobs are not included; use get_part.',
    kind=OpKind.READ,
    input=ListPartsInput,
    output=PartList,
)
def list_parts(params: ListPartsInput, ctx: OpContext):
    return {'parts': PartService.get_all(params.season_id, params.category_id)}


@op(
    name='get_part',
    description='Get one part with all of its jobs, in run order, and their operations.',
    kind=OpKind.READ,
    input=PartRef,
    output=Part,
)
def get_part(params: PartRef, ctx: OpContext):
    return require(PartService.get(params.part_id), 'Part')


@op(
    name='create_part',
    description='Create a part: one piece of stock. It starts with no jobs; '
                'add them with create_job.',
    kind=OpKind.WRITE,
    input=CreatePartInput,
    output=Part,
)
def create_part(params: CreatePartInput, ctx: OpContext):
    return PartService.create(params.model_dump())


@op(
    name='update_part',
    description="Change a part's name, category, material or tube length. Only "
                'the fields sent are changed. Jobs are changed with update_job '
                'or save_part_jobs.',
    kind=OpKind.WRITE,
    input=UpdatePartInput,
    output=Part,
)
def update_part(params: UpdatePartInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'part_id'})
    return PartService.update(params.part_id, changes)


@op(
    name='set_tube_side',
    description='Tube parts: decide what a side with no jobs is. Every tube '
                "has four sides. 'none' means nothing is cut on it; 'same' means "
                'it gets the opposite side\'s cuts, mirrored across the face, as '
                'for holes that line up through the tube. A side gets cuts of '
                'its own by having a job put on it (tube_side on the job).',
    kind=OpKind.WRITE,
    input=SetTubeSideInput,
    output=Part,
)
def set_tube_side(params: SetTubeSideInput, ctx: OpContext):
    return TubeService.set_side(params.part_id, params.side, params.answer)


@op(
    name='cut_off_tube',
    description='Tube parts: cut the tube through at a distance along it, by '
                'adding one straight cut across each of the four sides, one '
                'wall deep. The cuts are ordinary line operations afterwards.',
    kind=OpKind.WRITE,
    input=CutOffTubeInput,
    output=Part,
)
def cut_off_tube(params: CutOffTubeInput, ctx: OpContext):
    return TubeService.cut_off(params.part_id, params.x, params.keep, params.tool_id)


@op(
    name='duplicate_part',
    description='Copy a part, with all of its jobs and their operations, as a '
                'new part. Can copy into another season.',
    kind=OpKind.WRITE,
    input=DuplicatePartInput,
    output=Part,
)
def duplicate_part(params: DuplicatePartInput, ctx: OpContext):
    return PartService.duplicate(params.part_id, params.name, params.season_id)


@op(
    name='delete_part',
    description='Permanently delete a part and all of its jobs.',
    kind=OpKind.DESTRUCTIVE,
    input=PartRef,
    output=PartDeleted,
)
def delete_part(params: PartRef, ctx: OpContext):
    if not PartService.delete(params.part_id):
        raise OpNotFound('Part not found')
    return {'part_id': params.part_id}
