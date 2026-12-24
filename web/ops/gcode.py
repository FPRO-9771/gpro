"""G-code ops: preview, validate, cutting parameters, generate, download."""
from contextlib import contextmanager
from typing import Dict, List, Literal, Optional

from pydantic import Field

from web.ops.core import (
    FileOutput, OpContext, OpError, OpInput, OpInvalid, OpKind, OpOutput, op, require
)
from web.ops.jobs import JobRef, SavedJob, saved_job_changes
from web.ops.operations import Operation, dump_operations
from web.ops.parts import PartRef
from web.services.gcode_service import GCodeService
from web.services.job_service import JobService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService

CoordsMode = Literal['off', 'feature', 'toolpath']

_UNSAVED_HELP = 'Operations to use instead of the saved ones, to check unsaved changes.'


# --- Shapes ---

class PreviewJobInput(OpInput):
    job_id: str = Field(description='Job id (UUID).')
    operations: Optional[List[Operation]] = Field(default=None, description=_UNSAVED_HELP)
    coords_mode: CoordsMode = Field(
        default='off',
        description="Coordinate labels: 'off', 'feature' (as designed) or "
                    "'toolpath' (after tool compensation).")


class ValidateJobInput(OpInput):
    job_id: str = Field(description='Job id (UUID).')
    operations: Optional[List[Operation]] = Field(default=None, description=_UNSAVED_HELP)


class _UnsavedPartInput(OpInput):
    part_id: str = Field(description='Part id (UUID).')
    jobs: Optional[List[SavedJob]] = Field(
        default=None,
        description='To check unsaved changes: every job of the part, once each, in '
                    'the order they are to run, as for save_part_jobs. Nothing is saved. '
                    'Leave out to use the saved jobs.')

    def job_changes(self) -> Optional[List[dict]]:
        """The unsaved jobs as JobService takes them, or None for the saved jobs."""
        return None if self.jobs is None else saved_job_changes(self.jobs)


class PreviewPartInput(_UnsavedPartInput):
    coords_mode: CoordsMode = Field(
        default='off',
        description="Coordinate labels: 'off', 'feature' (as designed) or "
                    "'toolpath' (after tool compensation).")
    face: Optional[Literal['wide', 'narrow']] = Field(
        default=None,
        description="Tube stock only: draw the jobs cut on this face, 'wide' or "
                    "'narrow'. Defaults to the face of the first job.")


class ValidatePartInput(_UnsavedPartInput):
    pass


class Preview(OpOutput):
    svg: str


class PreviewedJob(OpOutput):
    job_id: str
    color: str
    face: Optional[str] = None
    drawn: bool


class PartPreview(OpOutput):
    """One drawing of a part. Each job is an SVG group with data-job; operations
    have data-op and points data-point, holding their ids."""
    svg: str
    face: Optional[str] = None
    jobs: List[PreviewedJob]


class ValidationResult(OpOutput):
    valid: bool
    errors: List[str]
    warnings: List[str]


class ValidationIssue(OpOutput):
    """One error or warning, and the operation and point it is about (null if
    it is about the job as a whole; a problem with a path names no point,
    unless it is with one arc of it). ``about`` is set for a fault found in
    the G-code itself: 'operation' (put right in that operation), 'parameters'
    (the material's cutting parameters for the tool), 'settings' (the shop's
    heights), 'machine' or 'program' (not something drawn: tell a mentor)."""
    severity: str
    message: str
    operation_id: Optional[str] = None
    point_id: Optional[str] = None
    about: Optional[str] = None


class JobValidation(ValidationResult):
    """``issues`` is the errors and warnings again, each with where it is."""
    job_id: str
    name: str
    issues: List[ValidationIssue]


class PartValidation(OpOutput):
    """``valid`` is true when every job can be generated."""
    valid: bool
    jobs: List[JobValidation]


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
    """``dialect`` names the controller the program is written for: 'mach3'
    (main program plus M98 subroutine files) or 'grblhal' (one program)."""
    folder_name: str
    dialect: str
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
    description='Draw a job as an SVG: stock outline, holes, cuts and tool '
                'compensation. Use it to check work visually.',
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
    description='Check a job before generating G-code. Errors block '
                'generation (missing tool, out of machine bounds...); warnings '
                'flag risky settings.',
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
    description='Draw every job of a part on one SVG, each job in its own '
                'colour: stock outline, origin, holes, cuts and tool '
                'compensation. Use it to check that the jobs of a part agree '
                'with each other.',
    kind=OpKind.READ,
    input=PreviewPartInput,
    output=PartPreview,
)
def preview_part(params: PreviewPartInput, ctx: OpContext):
    part, jobs = JobService.drafts(params.part_id, params.job_changes())
    with _engine_errors():
        return GCodeService.generate_part_preview(part, jobs, params.coords_mode, params.face)


@op(
    name='validate_part',
    description='Check every job of a part before generating G-code, as '
                'validate_job does for one job. Each job comes back with its '
                'errors and warnings as text, and again as issues: one entry '
                'per error or warning with its severity and the operation and '
                'point it is about.',
    kind=OpKind.READ,
    input=ValidatePartInput,
    output=PartValidation,
)
def validate_part(params: ValidatePartInput, ctx: OpContext):
    _, jobs = JobService.drafts(params.part_id, params.job_changes())
    with _engine_errors():
        results = GCodeService.validate_part(jobs)
    return {'valid': all(result['valid'] for result in results), 'jobs': results}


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
    description='Generate the G-code for a job and return it as text, in the '
                "dialect of the machine's controller: the main program, plus its "
                'subroutine files where the controller has them. Does not run anything.',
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
                'the files to copy to the machine. config.txt in the ZIP names '
                'the dialect it is written in.',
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
                'one ZIP, with a folder per job numbered in run order. Refused '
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
