"""Part ops: seasons, projects, categories and parts (list, read, create, edit, duplicate, delete)."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field, model_validator

from web.ops.core import (
    SOURCE_MCP, NoInput, OpContext, OpInput, OpInvalid, OpKind, OpOutput, op, require
)
from web.ops.jobs import Job
from web.models import Part as PartModel
from web.services.document_service import DocumentService
from web.services.onshape_export_service import OnshapeExportService
from web.services.part_service import PartService
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService
from web.services.tube_service import TubeService


# --- Shapes ---

class Season(OpOutput):
    id: int
    name: str


TubeAxis = Literal['x', 'y']
_TUBE_AXIS_HELP = ('Tubes only: the machine axis the tube lies along. Operations have X along '
                   'the tube either way.')


class SeasonList(OpOutput):
    seasons: List[Season]
    current_season_id: Optional[int] = None


class ProjectRef(OpOutput):
    id: int
    name: str


class Project(ProjectRef):
    """``modified_at`` is the latest change to any of its parts."""
    season: Season
    cut_count: int = 0
    print_count: int = 0
    buy_count: int = 0
    modified_at: Optional[datetime] = None


class ProjectLink(OpOutput):
    name: str
    url: str
    note: str = ''


class ProjectPage(Project):
    """``counting_since`` is when its build list was turned on, or null."""
    description: str = ''
    links: List[ProjectLink]
    counting_since: Optional[datetime] = None


class ProjectList(OpOutput):
    projects: List[Project]


class ProjectDeleted(OpOutput):
    project_id: int
    deleted: bool = True


class PartsMoved(OpOutput):
    count: int


class OnshapePlace(OpOutput):
    """Where to file an Onshape part. Null and '' if GPRO can't tell."""
    project_id: Optional[int] = None
    category: str = ''


class Category(OpOutput):
    id: int
    name: str


class CategoryList(OpOutput):
    categories: List[Category]


class PartSummary(OpOutput):
    """A part without its jobs. ``onshape`` is how it stands there: null (not in Onshape),
    'current', 'changed' (since it was sent), 'imported', 'unfinished' or 'unknown'."""
    id: str
    name: str
    season: Season
    project: ProjectRef
    category: Category
    material_id: Optional[str] = None
    working_length: Optional[float] = None
    version: int
    job_count: int
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None
    onshape: Optional[str] = None
    onshape_changes: List[str] = Field(default_factory=list)


class TubeSide(OpOutput):
    """One side of a tube. ``answer`` is 'cuts' (it has jobs), 'none' (no
    cuts), 'same' (the opposite side's cuts, mirrored) or null: not decided."""
    side: int
    width: float
    opposite: int
    job_count: int
    answer: Optional[str] = None


def _onshape(link) -> dict:
    link = OnshapeExportService.with_state(link)
    return {'onshape': link.state, 'onshape_changes': link.changes} if link else {}


class Part(PartSummary):
    jobs: List[Job]
    tube_sides: List[TubeSide] = Field(default_factory=list)
    tube_axis: Optional[str] = None

    @model_validator(mode='before')
    @classmethod
    def _sides(cls, part):
        # From a database part, the four sides are worked out, not read
        if isinstance(part, PartModel):
            return {**{name: getattr(part, name) for name in PartSummary.model_fields
                       if not name.startswith('onshape')}, **_onshape(part.onshape_link),
                    'jobs': part.jobs, 'tube_sides': TubeService.sides(part),
                    'tube_axis': TubeService.axis(part)}
        return part


class PartList(OpOutput):
    parts: List[PartSummary]


class PartDeleted(OpOutput):
    part_id: str
    name: str
    deleted: bool = True


class DeletedPart(OpOutput):
    id: str
    name: str
    deleted_at: datetime
    deleted_by: Optional[str] = None


class DeletedPartList(OpOutput):
    parts: List[DeletedPart]


class DeletePartInput(OpInput):
    part_id: str = Field(description='Part id.')
    name: str = Field(default=None, description="The part's name, to be sure it is the right one.")


class PartRef(OpInput):
    part_id: str = Field(description='Part id.')


class SeasonRef(OpInput):
    season_id: int = Field(description='Season id from list_seasons.')


class CreateSeasonInput(OpInput):
    name: str = Field(min_length=1, max_length=50, description='Season name, e.g. "2027".')


class ListProjectsInput(OpInput):
    season_id: Optional[int] = Field(
        default=None, description='From list_seasons. Default: every season.')


class CreateProjectInput(OpInput):
    name: str = Field(min_length=1, max_length=100, description='Project name, e.g. "Competition Robot".')
    season_id: Optional[int] = Field(
        default=None, description='From list_seasons. Default: the current season.')


class ProjectIdInput(OpInput):
    project_id: int = Field(description='Project id from list_projects.')


class ProjectLinkInput(OpInput):
    url: str = Field(min_length=1, max_length=2000, description='Web address.')
    name: str = Field(default='', max_length=100, description="Default: the site's.")
    note: str = Field(default='', max_length=200, description='What it is for.')


class UpdateProjectInput(ProjectIdInput):
    """Only the fields that are sent are changed."""
    name: str = Field(default=None, min_length=1, max_length=100, description='New name.')
    season_id: int = Field(
        default=None, description='From list_seasons, to move it and all its parts to another season.')
    description: str = Field(default=None, max_length=5000, description='A few sentences of plain text.')
    links: List[ProjectLinkInput] = Field(
        default=None, max_length=50, description='Every link, in order: replaces those it has.')
    counting: bool = Field(default=None, description='Whether its parts are counted (get_build_list).')


class MovePartsInput(OpInput):
    part_ids: List[str] = Field(
        default_factory=list, max_length=500, description='Ids from list_parts.')
    printed_part_ids: List[str] = Field(
        default_factory=list, max_length=500, description='Ids from list_printed_parts.')
    bought_item_ids: List[str] = Field(
        default_factory=list, max_length=500, description='Ids from get_build_list.')
    project_id: Optional[int] = Field(
        default=None, description='From list_projects. Default: each stays in its own.')
    category: Optional[str] = Field(
        default=None, min_length=1, max_length=100,
        description='Category name. A new name creates one. Default: each keeps its own.')


class OnshapePartInput(OpInput):
    onshape_id: str = Field(description='Part id from browse_onshape or get_onshape_document.')


class RenameCategoryInput(OpInput):
    category_id: int = Field(description='Category id from list_categories.')
    name: str = Field(min_length=1, max_length=100, description='New name for the category.')


class ListPartsInput(OpInput):
    season_id: Optional[int] = Field(
        default=None,
        description='From list_seasons. Default: the current season.')
    project_id: Optional[int] = Field(
        default=None, description='From list_projects. Default: every project of the season.')
    category_id: Optional[int] = Field(
        default=None, description='From list_categories. Default: all.')


class CreatePartInput(OpInput):
    name: str = Field(min_length=1, max_length=200, description='Part name.')
    project_id: int = Field(description='The robot or other project it is for, from list_projects.')
    category: str = Field(
        min_length=1, max_length=100,
        description='Category name, e.g. "Shooter". A new name creates one.')
    material_id: Optional[str] = Field(
        default=None, description='From list_materials.')
    working_length: Optional[float] = Field(
        default=None, gt=0, description='Tubes only: length in inches.')
    tube_axis: TubeAxis = Field(default='y', description=_TUBE_AXIS_HELP + ' Default: y.')


class UpdatePartInput(OpInput):
    """Only the fields that are sent are changed."""
    part_id: str = Field(description='Part id.')
    name: str = Field(default=None, min_length=1, max_length=200, description='New part name.')
    category: str = Field(
        default=None, min_length=1, max_length=100,
        description='Category name. A new name creates one.')
    project_id: int = Field(default=None, description='From list_projects, to move it to another project.')
    material_id: Optional[str] = Field(
        default=None, description='From list_materials. Null for none.')
    working_length: Optional[float] = Field(
        default=None, gt=0,
        description='Tubes only: length in inches. Null to clear.')
    tube_axis: TubeAxis = Field(default=None, description=_TUBE_AXIS_HELP)


class SetTubeSideInput(OpInput):
    part_id: str = Field(description='Part id.')
    side: int = Field(ge=1, le=4, description='1 and 3 are the wide sides.')
    answer: Optional[Literal['none', 'same']] = Field(
        default=None,
        description="'none': no cuts. 'same': the opposite side's cuts, mirrored, as for "
                    'holes through the tube. Null: undecided.')


class CutOffTubeInput(OpInput):
    part_id: str = Field(description='Part id.')
    x: float = Field(gt=0, description='Where to cut: inches from the end on the stop.')
    keep: Literal['start', 'end'] = Field(
        description="The piece to keep: 'start' is from the stop to x. The tool's width "
                    'comes off the other.')
    tool_id: Optional[int] = Field(
        default=None,
        description="End mill for any cut jobs added, from list_tools. Default: the one in "
                    "the part's first cut job.")


class DuplicatePartInput(OpInput):
    part_id: str = Field(description='The part to copy.')
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200,
        description='Default: "<name> (Copy)".')
    project_id: Optional[int] = Field(
        default=None,
        description="From list_projects. Default: the original's project.")


# --- Season, project and category ops ---

@op(
    name='list_seasons',
    description='List the seasons, and which is current.',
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
    description='Choose the current season: the one new projects go into and the '
                'part list shows by default.',
    kind=OpKind.WRITE,
    input=SeasonRef,
    output=Season,
)
def set_current_season(params: SeasonRef, ctx: OpContext):
    return SettingsService.set_current_season(params.season_id)


def _with_contents(projects, shape=Project):
    """Projects, each with how much is in it."""
    contents = ProjectService.contents()
    return [shape.model_validate(project).model_copy(update=contents.get(project.id, {}))
            for project in projects]


@op(
    name='list_projects',
    description='List the projects parts are filed under: robots, and other things made together. '
                'Each is in one season.',
    kind=OpKind.READ,
    input=ListProjectsInput,
    output=ProjectList,
)
def list_projects(params: ListProjectsInput, ctx: OpContext):
    return {'projects': _with_contents(ProjectService.get_all(params.season_id))}


@op(
    name='get_project',
    description="Get a project's description and links. For its parts, use get_build_list.",
    kind=OpKind.READ,
    input=ProjectIdInput,
    output=ProjectPage,
)
def get_project(params: ProjectIdInput, ctx: OpContext):
    return _with_contents([ProjectService.require(params.project_id)], ProjectPage)[0]


@op(
    name='create_project',
    description="Add a project to a season. Only when asked. Name a robot's like its Onshape document.",
    kind=OpKind.WRITE,
    input=CreateProjectInput,
    output=Project,
)
def create_project(params: CreateProjectInput, ctx: OpContext):
    return ProjectService.create(params.name, params.season_id)


@op(
    name='update_project',
    description="Change a project's name, season, description or links. Only the fields sent change.",
    kind=OpKind.WRITE,
    input=UpdateProjectInput,
    output=Project,
)
def update_project(params: UpdateProjectInput, ctx: OpContext):
    was = ProjectService.require(params.project_id).name
    project = ProjectService.update(
        params.project_id, params.model_dump(exclude_unset=True, exclude={'project_id'}))
    if project.name != was:
        DocumentService.project_renamed(project, ctx.ticket)
    return _with_contents([project])[0]


@op(
    name='delete_project',
    description='Delete a project that has no parts in it.',
    kind=OpKind.DESTRUCTIVE,
    input=ProjectIdInput,
    output=ProjectDeleted,
)
def delete_project(params: ProjectIdInput, ctx: OpContext):
    DocumentService.require_none(params.project_id, ctx.ticket)
    ProjectService.delete(params.project_id)
    return {'project_id': params.project_id}


@op(
    name='suggest_onshape_place',
    description='The project and category an Onshape part most likely belongs in, from its '
                'document and folder of tabs. Free.',
    kind=OpKind.READ,
    input=OnshapePartInput,
    output=OnshapePlace,
)
def suggest_onshape_place(params: OnshapePartInput, ctx: OpContext):
    return ProjectService.suggest(params.onshape_id, ctx.mentor)


@op(
    name='list_categories',
    description='List the categories (robot subsystems) parts are filed under.',
    kind=OpKind.READ,
    input=NoInput,
    output=CategoryList,
)
def list_categories(params: NoInput, ctx: OpContext):
    return {'categories': SettingsService.get_categories()}


@op(
    name='rename_category',
    description='Rename a category, for every part in it in every project.',
    kind=OpKind.WRITE,
    input=RenameCategoryInput,
    output=Category,
)
def rename_category(params: RenameCategoryInput, ctx: OpContext):
    return SettingsService.rename_category(params.category_id, params.name)


# --- Part ops ---

@op(
    name='list_parts',
    description="List a season's or project's parts to cut, without their jobs. For 3D printed ones, use list_printed_parts.",
    kind=OpKind.READ,
    input=ListPartsInput,
    output=PartList,
)
def list_parts(params: ListPartsInput, ctx: OpContext):
    states = OnshapeExportService.states()
    return {'parts': [PartSummary.model_validate(part).model_copy(update={'onshape': states.get(part.id)})
                      for part in PartService.get_all(
                          params.season_id, params.category_id, params.project_id)]}


@op(
    name='get_part',
    description='Get a part with its jobs, in run order, and their operations.',
    kind=OpKind.READ,
    input=PartRef,
    output=Part,
)
def get_part(params: PartRef, ctx: OpContext):
    return require(PartService.get(params.part_id), 'Part')


@op(
    name='create_part',
    description='Create a part: one piece of stock, with no jobs yet.',
    kind=OpKind.WRITE,
    input=CreatePartInput,
    output=Part,
)
def create_part(params: CreatePartInput, ctx: OpContext):
    return PartService.create(params.model_dump())


@op(
    name='update_part',
    description="Change a part's name, project, category, material, tube length "
                'or tube axis. Only the fields sent change.',
    kind=OpKind.WRITE,
    input=UpdatePartInput,
    output=Part,
)
def update_part(params: UpdatePartInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'part_id'})
    return PartService.update(params.part_id, changes)


@op(
    name='move_parts',
    description='Move parts, and things to buy, to another project or category. Name categories '
                'like the folders of tabs in Onshape.',
    kind=OpKind.WRITE,
    input=MovePartsInput,
    output=PartsMoved,
)
def move_parts(params: MovePartsInput, ctx: OpContext):
    if not (params.part_ids or params.printed_part_ids or params.bought_item_ids):
        raise OpInvalid('Choose at least one part to move.')
    return {'count': PartService.move(**params.model_dump())}


@op(
    name='set_tube_side',
    description='Say what a tube side with no jobs is. To cut a side, give it a '
                'job instead (tube_side on the job).',
    kind=OpKind.WRITE,
    input=SetTubeSideInput,
    output=Part,
)
def set_tube_side(params: SetTubeSideInput, ctx: OpContext):
    return TubeService.set_side(params.part_id, params.side, params.answer)


@op(
    name='cut_off_tube',
    description='Cut a tube to length: adds a line operation across each of its '
                'four sides.',
    kind=OpKind.WRITE,
    input=CutOffTubeInput,
    output=Part,
)
def cut_off_tube(params: CutOffTubeInput, ctx: OpContext):
    return TubeService.cut_off(params.part_id, params.x, params.keep, params.tool_id)


@op(
    name='duplicate_part',
    description='Copy a part and its jobs as a new part.',
    kind=OpKind.WRITE,
    input=DuplicatePartInput,
    output=Part,
)
def duplicate_part(params: DuplicatePartInput, ctx: OpContext):
    return PartService.duplicate(params.part_id, params.name, params.project_id)


@op(
    name='delete_part',
    description='Delete a part and its jobs. A person can restore it in GPRO. Nothing in Onshape changes.',
    kind=OpKind.DESTRUCTIVE,
    input=DeletePartInput,
    output=PartDeleted,
)
def delete_part(params: DeletePartInput, ctx: OpContext):
    part = require(PartService.get(params.part_id), 'Part')
    if ctx.source == SOURCE_MCP and not params.name:
        raise OpInvalid("Send the part's name too, to be sure it is the right one.")
    if params.name and params.name.strip().lower() != part.name.strip().lower():
        raise OpInvalid(f'That part is called "{part.name}", not "{params.name}". Nothing was deleted.')
    name = part.name
    PartService.delete(params.part_id, ctx.actor)
    return {'part_id': params.part_id, 'name': name}


@op(
    name='list_deleted_parts',
    description='Deleted parts that can be put back, the latest first.',
    kind=OpKind.READ,
    input=NoInput,
    output=DeletedPartList,
)
def list_deleted_parts(params: NoInput, ctx: OpContext):
    return {'parts': PartService.get_deleted()}


@op(
    name='restore_part',
    description='Put a deleted part back, with its jobs and its link to Onshape.',
    kind=OpKind.WRITE,
    input=PartRef,
    output=Part,
)
def restore_part(params: PartRef, ctx: OpContext):
    return PartService.restore(params.part_id)
