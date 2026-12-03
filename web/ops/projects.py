"""Project ops: list, read, create, edit, duplicate, delete."""
from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import Field, field_validator

from web.ops.core import (
    NoInput, OpContext, OpInput, OpKind, OpNotFound, OpOutput, op, require
)
from web.services.project_service import ProjectService

ProjectType = Literal['drill', 'cut']
TubeOrientation = Literal['wide', 'narrow']


# --- Shapes ---

class Operations(OpOutput):
    """A project's operations, grouped by type. All coordinates are in inches.

    Items are stored as written by the editor. Each has an ``id`` and a
    ``type`` of 'single' or a pattern ('pattern_linear', 'pattern_grid').
    """
    drill_holes: List[Dict[str, Any]] = Field(
        default_factory=list,
        description='Drilled holes. Single: x, y. Linear pattern: start_x, start_y, '
                    'axis, spacing, count. Grid: start_x, start_y, x_spacing, '
                    'y_spacing, x_count, y_count.')
    circular_cuts: List[Dict[str, Any]] = Field(
        default_factory=list,
        description='Milled circles. center_x, center_y, diameter, compensation '
                    '(interior, exterior or none), optional lead-in settings.')
    hexagonal_cuts: List[Dict[str, Any]] = Field(
        default_factory=list,
        description='Milled point-up hexagons. center_x, center_y, flat_to_flat, '
                    'compensation, optional lead-in settings.')
    line_cuts: List[Dict[str, Any]] = Field(
        default_factory=list,
        description='Milled paths. points (list of x, y, with optional arcs), '
                    'compensation, hold_time, optional lead-in settings.')


class Project(OpOutput):
    id: str
    name: str
    project_type: str
    material_id: Optional[str] = None
    drill_tool_id: Optional[int] = None
    end_mill_tool_id: Optional[int] = None
    operations: Operations = Field(default_factory=Operations)
    tube_void_skip: Optional[bool] = None
    working_length: Optional[float] = None
    tube_orientation: Optional[str] = None
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None

    @field_validator('operations', mode='before')
    @classmethod
    def _empty_operations(cls, value):
        return value or {}


class ProjectList(OpOutput):
    projects: List[Project]


class ProjectDeleted(OpOutput):
    project_id: str
    deleted: bool = True


class ProjectRef(OpInput):
    project_id: str = Field(description='Project id (UUID).')


class _ProjectInput(OpInput):
    """Shared input behaviour for create and update."""

    @field_validator('material_id', mode='before', check_fields=False)
    @classmethod
    def _blank_material_is_none(cls, value):
        return value or None


class CreateProjectInput(_ProjectInput):
    name: str = Field(min_length=1, description='Project name.')
    project_type: ProjectType = Field(
        description="'drill' for drilled holes, 'cut' for milled circles, hexagons and paths.")
    material_id: Optional[str] = Field(
        default=None, description='Material id from list_materials.')
    drill_tool_id: Optional[int] = Field(
        default=None, description='Drill tool id from list_tools (drill projects).')
    end_mill_tool_id: Optional[int] = Field(
        default=None, description='End mill tool id from list_tools (cut projects).')
    tube_void_skip: bool = Field(
        default=False, description='Skip moves through the hollow centre of a tube.')
    working_length: Optional[float] = Field(
        default=None, gt=0, description='Length of tube being machined, in inches.')
    tube_orientation: Optional[TubeOrientation] = Field(
        default=None, description="Which tube face is up: 'wide' or 'narrow'.")


class UpdateProjectInput(_ProjectInput):
    """Only the fields that are sent are changed."""
    project_id: str = Field(description='Project id (UUID).')
    name: str = Field(default=None, min_length=1, description='New project name.')
    project_type: ProjectType = Field(
        default=None, description="'drill' or 'cut'.")
    material_id: Optional[str] = Field(
        default=None, description='Material id from list_materials, or null for none.')
    drill_tool_id: Optional[int] = Field(
        default=None, description='Drill tool id from list_tools, or null for none.')
    end_mill_tool_id: Optional[int] = Field(
        default=None, description='End mill tool id from list_tools, or null for none.')
    operations: Operations = Field(
        default=None, description='Replaces all of the project\'s operations.')
    tube_void_skip: bool = Field(
        default=None, description='Skip moves through the hollow centre of a tube.')
    working_length: Optional[float] = Field(
        default=None, gt=0, description='Length of tube being machined, in inches.')
    tube_orientation: Optional[TubeOrientation] = Field(
        default=None, description="Which tube face is up: 'wide' or 'narrow'.")


class DuplicateProjectInput(OpInput):
    project_id: str = Field(description='Id of the project to copy.')
    name: Optional[str] = Field(
        default=None, description='Name for the copy. Defaults to "<name> (Copy)".')


# --- Ops ---

@op(
    name='list_projects',
    description='List all projects, most recently modified first.',
    kind=OpKind.READ,
    input=NoInput,
    output=ProjectList,
)
def list_projects(params: NoInput, ctx: OpContext):
    return {'projects': ProjectService.get_all()}


@op(
    name='get_project',
    description='Get one project with all of its operations.',
    kind=OpKind.READ,
    input=ProjectRef,
    output=Project,
)
def get_project(params: ProjectRef, ctx: OpContext):
    return require(ProjectService.get(params.project_id), 'Project')


@op(
    name='create_project',
    description='Create a new, empty drill or cut project.',
    kind=OpKind.WRITE,
    input=CreateProjectInput,
    output=Project,
)
def create_project(params: CreateProjectInput, ctx: OpContext):
    return ProjectService.create(params.model_dump())


@op(
    name='update_project',
    description='Change a project. Only the fields sent are changed; sending '
                'operations replaces the whole operations set.',
    kind=OpKind.WRITE,
    input=UpdateProjectInput,
    output=Project,
)
def update_project(params: UpdateProjectInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'project_id'})
    if 'operations' in changes:
        changes['operations'] = params.operations.model_dump()
    return require(ProjectService.save(params.project_id, changes), 'Project')


@op(
    name='duplicate_project',
    description='Copy a project, including all of its operations, as a new project.',
    kind=OpKind.WRITE,
    input=DuplicateProjectInput,
    output=Project,
)
def duplicate_project(params: DuplicateProjectInput, ctx: OpContext):
    return require(ProjectService.duplicate(params.project_id, params.name), 'Project')


@op(
    name='delete_project',
    description='Permanently delete a project and its operations.',
    kind=OpKind.DESTRUCTIVE,
    input=ProjectRef,
    output=ProjectDeleted,
)
def delete_project(params: ProjectRef, ctx: OpContext):
    if not ProjectService.delete(params.project_id):
        raise OpNotFound('Project not found')
    return {'project_id': params.project_id}
