"""G-code ops: preview, validate, cutting parameters, generate, download."""
from contextlib import contextmanager
from typing import Dict, List, Literal, Optional

from pydantic import Field

from web.ops.core import (
    FileOutput, OpContext, OpError, OpInput, OpInvalid, OpKind, OpOutput, op, require
)
from web.ops.projects import Operations, ProjectRef
from web.services.gcode_service import GCodeService
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService

CoordsMode = Literal['off', 'feature', 'toolpath']


# --- Shapes ---

class PreviewProjectInput(OpInput):
    project_id: str = Field(description='Project id (UUID).')
    operations: Optional[Operations] = Field(
        default=None,
        description='Operations to draw instead of the saved ones, to preview unsaved changes.')
    coords_mode: CoordsMode = Field(
        default='off',
        description="Coordinate labels: 'off', 'feature' (as designed) or "
                    "'toolpath' (after tool compensation).")


class Preview(OpOutput):
    svg: str


class PreviewProjectsInput(OpInput):
    project_ids: List[str] = Field(
        min_length=1, description='Ids of the projects to draw, for overlay comparison.')


class ProjectPreview(OpOutput):
    project_id: str
    name: str
    svg: Optional[str] = None
    error: Optional[str] = None


class ProjectPreviews(OpOutput):
    previews: List[ProjectPreview]


class ValidationResult(OpOutput):
    valid: bool
    errors: List[str]
    warnings: List[str]


class CuttingParamsInput(OpInput):
    material_id: str = Field(description='Material id from list_materials.')
    tool_id: int = Field(description='Tool id from list_tools.')


class CuttingParams(OpOutput):
    spindle_speed: Optional[float] = None
    feed_rate: Optional[float] = None
    plunge_rate: Optional[float] = None
    pecking_depth: Optional[float] = None
    pass_depth: Optional[float] = None
    material_depth: Optional[float] = None


class GeneratedGCode(OpOutput):
    project_name: str
    main_gcode: str
    subroutines: Dict[str, str]
    warnings: List[str]


# --- Helpers ---

@contextmanager
def _engine_errors():
    """Report G-code engine failures as op errors with the engine's message."""
    try:
        yield
    except OpError:
        raise
    except Exception as e:
        raise OpError(str(e)) from e


def _generatable_project(project_id: str):
    """Get a project that has what generation needs, or raise."""
    project = require(ProjectService.get(project_id), 'Project')
    if not project.material_id:
        raise OpInvalid('No material selected')
    if project.project_type == 'drill' and not project.drill_tool_id:
        raise OpInvalid('No drill tool selected')
    if project.project_type == 'cut' and not project.end_mill_tool_id:
        raise OpInvalid('No end mill tool selected')
    return project


# --- Ops ---

@op(
    name='preview_project',
    description='Draw a project as an SVG: stock outline, holes, cuts and tool '
                'compensation. Use it to check work visually.',
    kind=OpKind.READ,
    input=PreviewProjectInput,
    output=Preview,
)
def preview_project(params: PreviewProjectInput, ctx: OpContext):
    project = require(ProjectService.get(params.project_id), 'Project')
    operations = params.operations.model_dump() if params.operations else None
    with _engine_errors():
        svg = GCodeService.generate_preview_svg(project, operations, params.coords_mode)
    return {'svg': svg}


@op(
    name='preview_projects',
    description='Draw several projects as SVGs so they can be overlaid and '
                'compared. Unknown ids are skipped.',
    kind=OpKind.READ,
    input=PreviewProjectsInput,
    output=ProjectPreviews,
)
def preview_projects(params: PreviewProjectsInput, ctx: OpContext):
    previews = []
    for project_id in params.project_ids:
        project = ProjectService.get(project_id)
        if not project:
            continue
        preview = {'project_id': project.id, 'name': project.name}
        try:
            preview['svg'] = GCodeService.generate_preview_svg(project)
        except Exception as e:
            preview['error'] = str(e)
        previews.append(preview)
    return {'previews': previews}


@op(
    name='validate_project',
    description='Check a project before generating G-code. Errors block '
                'generation (missing tool, out of machine bounds...); warnings '
                'flag risky settings.',
    kind=OpKind.READ,
    input=ProjectRef,
    output=ValidationResult,
)
def validate_project(params: ProjectRef, ctx: OpContext):
    project = require(ProjectService.get(params.project_id), 'Project')
    errors = GCodeService.validate(project)
    return {
        'valid': not errors,
        'errors': errors,
        'warnings': GCodeService.get_validation_warnings(project),
    }


@op(
    name='get_cutting_params',
    description='Get the spindle speed, feed rate, plunge rate and depth per '
                'pass used for one material and tool combination.',
    kind=OpKind.READ,
    input=CuttingParamsInput,
    output=CuttingParams,
)
def get_cutting_params(params: CuttingParamsInput, ctx: OpContext):
    material = require(SettingsService.get_material(params.material_id), 'Material')
    tool = require(SettingsService.get_tool(params.tool_id), 'Tool')
    return require(
        GCodeService.get_gcode_params(material, tool.size, tool.tool_type),
        'Cutting parameters for this material and tool',
    )


@op(
    name='generate_gcode',
    description='Generate the G-code for a project and return it as text: the '
                'main program plus its subroutine files. Does not run anything.',
    kind=OpKind.OUTPUT,
    input=ProjectRef,
    output=GeneratedGCode,
)
def generate_gcode(params: ProjectRef, ctx: OpContext):
    project = _generatable_project(params.project_id)
    with _engine_errors():
        return GCodeService.get_gcode_preview(project)


@op(
    name='download_gcode',
    description='Generate the G-code for a project and return it as a ZIP of '
                'the files to copy to the machine.',
    kind=OpKind.OUTPUT,
    input=ProjectRef,
    output=FileOutput,
)
def download_gcode(params: ProjectRef, ctx: OpContext):
    project = _generatable_project(params.project_id)
    with _engine_errors():
        zip_bytes, filename = GCodeService.generate_download(project)
    return {'filename': filename, 'mimetype': 'application/zip', 'content': zip_bytes}
