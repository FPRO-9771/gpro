"""G-code ops: preview, validate, cutting parameters, generate, download."""
from contextlib import contextmanager
from typing import Annotated, Dict, List, Literal, Optional

from pydantic import Field, WithJsonSchema

from web.ops.core import (
    SOURCE_MCP, FileOutput, OpContext, OpError, OpInput, OpInvalid, OpKind, OpOutput, op, require
)
from web.ops.jobs import JobRef, SavedJob, saved_job_changes
from web.ops.operations import Operation, dump_operations
from web.ops.parts import PartRef
from web.services.gcode_service import GCodeService
from web.services.job_service import JobService
from web.services.onshape_export_service import OnshapeExportService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService

CoordsMode = Literal['off', 'feature', 'toolpath']

_COORDS_HELP = "Label coordinates as designed ('feature') or after compensation ('toolpath')."
_DETAIL_HELP = (
    "'full' adds every hole, cutting order, path corners and a grid. Use sparingly, only when "
    "'short' can't answer. A large one returns its size instead: 'full_confirmed' draws it, once "
    'the user agrees.')

# Unsaved work to check. It is validated in full, but its schema only points at the
# op that saves it, so that four tools don't each repeat the whole operation schema.
_LOOSE = WithJsonSchema({'type': 'array', 'items': {'type': 'object'}})
UnsavedOperations = Annotated[List[Operation], _LOOSE]
UnsavedJobs = Annotated[List[SavedJob], _LOOSE]
_UNSAVED_OPERATIONS_HELP = (
    'Unsaved operations to check, in the shape update_job takes. Default: the saved ones.')


# --- Shapes ---

class _DrawingInput(OpInput):
    """How to draw. ``detail`` is acted on by MCP (web/mcp/render.py): the web
    pages always get the whole drawing."""
    coords_mode: CoordsMode = Field(default='off', description=_COORDS_HELP)
    detail: Literal['short', 'full', 'full_confirmed'] = Field(default='short', description=_DETAIL_HELP)


class PreviewJobInput(_DrawingInput):
    job_id: str = Field(description='Job id.')
    operations: Optional[UnsavedOperations] = Field(
        default=None, description=_UNSAVED_OPERATIONS_HELP)


class ValidateJobInput(OpInput):
    job_id: str = Field(description='Job id.')
    operations: Optional[UnsavedOperations] = Field(
        default=None, description=_UNSAVED_OPERATIONS_HELP)


class _UnsavedPartInput(OpInput):
    part_id: str = Field(description='Part id.')
    jobs: Optional[UnsavedJobs] = Field(
        default=None,
        description='Unsaved jobs to check, in the shape save_part_jobs takes. '
                    'Default: the saved ones.')

    def job_changes(self) -> Optional[List[dict]]:
        """The unsaved jobs as JobService takes them, or None for the saved jobs."""
        return None if self.jobs is None else saved_job_changes(self.jobs)


class PreviewPartInput(_DrawingInput, _UnsavedPartInput):
    pass


class ValidatePartInput(_UnsavedPartInput):
    pass


class Preview(OpOutput):
    svg: str


class PreviewedJob(OpOutput):
    job_id: str
    color: str
    side: Optional[int] = None


class PartPreview(OpOutput):
    """One drawing of a part. Each job is an SVG group with data-job; operations
    have data-op and points data-point, holding their ids. A tube is drawn as
    its four sides, one above another; a side that is the same as its opposite
    shows that side's jobs mirrored, under the ids they come from."""
    svg: str
    jobs: List[PreviewedJob]


class ValidationResult(OpOutput):
    valid: bool
    errors: List[str]
    warnings: List[str]


class ValidationIssue(OpOutput):
    """One error or warning, and the operation and point it is about (null if
    it is about the job as a whole; a problem with a path names no point)."""
    severity: str
    message: str
    operation_id: Optional[str] = None
    point_id: Optional[str] = None


class JobValidation(ValidationResult):
    """``issues`` is the errors and warnings again, each with where it is."""
    job_id: str
    name: str
    issues: List[ValidationIssue]


class PartValidation(OpOutput):
    """``valid`` is true when every job can be generated. ``warnings`` are
    about the part as a whole, such as a side of a tube with nothing decided.
    ``onshape_problems``, for AI only, is why Onshape would refuse it: it may be fine to cut."""
    valid: bool
    warnings: List[str] = Field(default_factory=list)
    onshape_problems: List[str] = Field(default_factory=list)
    jobs: List[JobValidation]


class CuttingParamsInput(OpInput):
    material_id: str = Field(description='From list_materials.')
    tool_id: int = Field(description='From list_tools.')


class CuttingParams(OpOutput):
    spindle_speed: Optional[float] = None
    feed_rate: Optional[float] = None
    plunge_rate: Optional[float] = None
    pecking_depth: Optional[float] = None
    pass_depth: Optional[float] = None
    material_depth: Optional[float] = None


class GeneratedGCode(OpOutput):
    folder_name: str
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


def _generatable_job(job_id: str):
    """Get a job that has what generation needs, or raise."""
    job = require(JobService.get(job_id), 'Job')
    if not job.part.material_id:
        raise OpInvalid('No material selected')
    if not job.tool_id:
        raise OpInvalid(
            'No drill tool selected' if job.job_type == 'drill' else 'No end mill tool selected')
    return job


# --- Ops ---

@op(
    name='preview_job',
    description='Draw a job as an SVG, with its tool paths.',
    kind=OpKind.READ,
    input=PreviewJobInput,
    output=Preview,
)
def preview_job(params: PreviewJobInput, ctx: OpContext):
    job = require(JobService.get(params.job_id), 'Job')
    with _engine_errors():
        svg = GCodeService.generate_preview_svg(
            job, dump_operations(params.operations), params.coords_mode)
    return {'svg': svg}


@op(
    name='validate_job',
    description='Check a job. Errors block G-code; warnings flag risks.',
    kind=OpKind.READ,
    input=ValidateJobInput,
    output=ValidationResult,
)
def validate_job(params: ValidateJobInput, ctx: OpContext):
    job = require(JobService.get(params.job_id), 'Job')
    operations = dump_operations(params.operations)
    with _engine_errors():
        errors = GCodeService.validate(job, operations)
        warnings = GCodeService.get_validation_warnings(job, operations)
    return {'valid': not errors, 'errors': errors, 'warnings': warnings}


@op(
    name='preview_part',
    description="Draw all of a part's jobs on one SVG, with their tool paths.",
    kind=OpKind.READ,
    input=PreviewPartInput,
    output=PartPreview,
)
def preview_part(params: PreviewPartInput, ctx: OpContext):
    part, jobs = JobService.drafts(params.part_id, params.job_changes())
    with _engine_errors():
        return GCodeService.generate_part_preview(part, jobs, params.coords_mode)


@op(
    name='validate_part',
    description="Check all of a part's jobs. Errors block G-code; warnings flag "
                'risks.',
    kind=OpKind.READ,
    input=ValidatePartInput,
    output=PartValidation,
)
def validate_part(params: ValidatePartInput, ctx: OpContext):
    part, jobs = JobService.drafts(params.part_id, params.job_changes())
    with _engine_errors():
        results = GCodeService.validate_part(jobs)
        warnings = GCodeService.part_warnings(part, jobs)
    return {'valid': all(result['valid'] for result in results), 'warnings': warnings,
            # A person sees these in the Onshape window. Working them out for every edit would be slow
            'onshape_problems': OnshapeExportService.refusals(part, jobs) if ctx.source == SOURCE_MCP else [],
            'jobs': results}


@op(
    name='get_cutting_params',
    description='Get the speeds, feeds and depth per pass for one material and '
                'tool.',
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
    description='Generate the G-code for a job and return it as text: the '
                'main program plus its subroutine files. Does not run anything.',
    kind=OpKind.OUTPUT,
    input=JobRef,
    output=GeneratedGCode,
)
def generate_gcode(params: JobRef, ctx: OpContext):
    job = _generatable_job(params.job_id)
    with _engine_errors():
        return GCodeService.get_gcode_preview(job)


@op(
    name='download_gcode',
    description='Generate the G-code for one job and return it as a ZIP of '
                'the files to copy to the machine.',
    kind=OpKind.OUTPUT,
    input=JobRef,
    output=FileOutput,
)
def download_gcode(params: JobRef, ctx: OpContext):
    job = _generatable_job(params.job_id)
    with _engine_errors():
        zip_bytes, filename = GCodeService.generate_download(job)
    return {'filename': filename, 'mimetype': 'application/zip', 'content': zip_bytes}


@op(
    name='download_part',
    description='Generate the G-code for every job of a part and return it as '
                'one ZIP, with a folder per job numbered in run order. A tube '
                'is run a side at a time, and the folder names the side. Refused '
                'if any job cannot be generated.',
    kind=OpKind.OUTPUT,
    input=PartRef,
    output=FileOutput,
)
def download_part(params: PartRef, ctx: OpContext):
    part = require(PartService.get(params.part_id), 'Part')
    with _engine_errors():
        zip_bytes, filename = GCodeService.generate_part_download(part)
    return {'filename': filename, 'mimetype': 'application/zip', 'content': zip_bytes}
