"""Job ops: read, create, edit, move, reorder and delete the jobs of a part."""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from web.ops.core import OpContext, OpInput, OpKind, OpNotFound, OpOutput, op, require
from web.ops.operations import JobType, Operation, dump_operations
from web.services.job_service import JobService
from web.services.operation_service import OperationService

TubeOrientation = Literal['wide', 'narrow']
TubeAxis = Literal['x', 'y']

_OPERATIONS_HELP = (
    'A drill job holds drill operations; a cut job holds circle, hexagon and '
    'line operations, which run in that order. Leave ids out of new operations '
    'and points.'
)


# --- Shapes ---

class Job(OpOutput):
    id: str
    part_id: str
    position: int
    name: str
    job_type: str
    tool_id: Optional[int] = None
    operations: List[Operation] = Field(default_factory=list)
    tube_void_skip: bool = False
    tube_orientation: Optional[str] = None
    tube_axis: Optional[str] = None
    created_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None

    @field_validator('operations', mode='before')
    @classmethod
    def _empty_operations(cls, value):
        # Arcs saved by their centre are read as arcs by radius, as they are now saved
        return OperationService.arcs_by_radius(value)


class JobList(OpOutput):
    """A part's jobs, in run order."""
    part_id: str
    version: int
    jobs: List[Job]


class JobDeleted(OpOutput):
    job_id: str
    deleted: bool = True


class JobRef(OpInput):
    job_id: str = Field(description='Job id (UUID).')


class JobFields(BaseModel):
    """What can be changed on a job, listed once for update_job and save_part_jobs."""
    name: str = Field(default=None, min_length=1, max_length=200, description='New job name.')
    tool_id: Optional[int] = Field(
        default=None,
        description='Tool id from list_tools, or null for none: a drill for a drill '
                    'job, an end mill for a cut job.')
    tube_void_skip: bool = Field(
        default=None, description='Tube stock only: skip moves through the hollow centre.')
    tube_orientation: Optional[TubeOrientation] = Field(
        default=None, description="Tube stock only: which face is up, 'wide' or 'narrow'.")
    tube_axis: Optional[TubeAxis] = Field(
        default=None,
        description="Tube stock only: the machine axis the tube lies along, 'x' or 'y'.")

    def changes(self, exclude: set) -> dict:
        """The fields that were sent, with operations as the dicts a job stores."""
        changes = self.model_dump(exclude_unset=True, exclude=exclude | {'operations'})
        if 'operations' in self.model_fields_set:
            changes['operations'] = dump_operations(self.operations)
        return changes


class CreateJobInput(OpInput):
    part_id: str = Field(description='Id of the part to add the job to.')
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200,
        description='Job name. Defaults to "Drill" or "Cut", or "<name> (Copy)" for a copy.')
    job_type: Optional[JobType] = Field(
        default=None,
        description="'drill' for drilled holes, 'cut' for milled circles, hexagons and "
                    'paths. Needed unless copying; it cannot be changed later.')
    tool_id: Optional[int] = Field(
        default=None,
        description='Tool id from list_tools: a drill for a drill job, an end mill for a cut job.')
    copy_from_job_id: Optional[str] = Field(
        default=None,
        description='Id of a job in the same part to copy, with its tool and '
                    'operations, instead of starting empty.')
    tube_void_skip: bool = Field(
        default=False, description='Tube stock only: skip moves through the hollow centre.')
    tube_orientation: Optional[TubeOrientation] = Field(
        default=None, description="Tube stock only: which face is up, 'wide' or 'narrow'.")
    tube_axis: Optional[TubeAxis] = Field(
        default=None,
        description="Tube stock only: the machine axis the tube lies along, 'x' or 'y'.")


class UpdateJobInput(JobFields, OpInput):
    """Only the fields that are sent are changed."""
    job_id: str = Field(description='Job id (UUID).')
    operations: List[Operation] = Field(
        default=None, description="Replaces all of the job's operations. " + _OPERATIONS_HELP)


class SavedJob(JobFields, OpInput):
    """One job in save_part_jobs. Fields other than operations are changed only if sent."""
    job_id: str = Field(description='Job id (UUID).')
    operations: List[Operation] = Field(
        description="All of the job's operations, replacing what is saved. " + _OPERATIONS_HELP)


def saved_job_changes(jobs: List[SavedJob]) -> List[dict]:
    """Jobs sent as SavedJob, as JobService takes them."""
    return [{'job_id': job.job_id, **job.changes(exclude={'job_id'})} for job in jobs]


class SavePartJobsInput(OpInput):
    part_id: str = Field(description='Part id (UUID).')
    jobs: List[SavedJob] = Field(
        description="Every job of the part, once each, in the order they are to run.")


class MoveJobInput(OpInput):
    job_id: str = Field(description='Id of the job to move.')
    part_id: str = Field(description='Id of the part to move it to. It goes last in the run order.')


class ReorderJobsInput(OpInput):
    part_id: str = Field(description='Part id (UUID).')
    job_ids: List[str] = Field(
        description="Every job id of the part, once each, in the new run order.")


# --- Ops ---

@op(
    name='get_job',
    description='Get one job with its operations and points.',
    kind=OpKind.READ,
    input=JobRef,
    output=Job,
)
def get_job(params: JobRef, ctx: OpContext):
    return require(JobService.get(params.job_id), 'Job')


@op(
    name='create_job',
    description='Add a job to a part: one setup with one tool, giving one '
                'G-code program. Start empty with a job_type, or copy another '
                'job of the same part. It goes last in the run order.',
    kind=OpKind.WRITE,
    input=CreateJobInput,
    output=Job,
)
def create_job(params: CreateJobInput, ctx: OpContext):
    return JobService.create(params.part_id, params.model_dump(exclude={'part_id'}))


@op(
    name='update_job',
    description='Change one job. Only the fields sent are changed; sending '
                'operations replaces all of its operations.',
    kind=OpKind.WRITE,
    input=UpdateJobInput,
    output=Job,
)
def update_job(params: UpdateJobInput, ctx: OpContext):
    return JobService.update(params.job_id, params.changes(exclude={'job_id'}))


@op(
    name='save_part_jobs',
    description='Save every job of a part in one step: its run order, settings '
                'and operations. Either all jobs are saved or none are. Does '
                'not add or remove jobs: create_job adds one.',
    kind=OpKind.WRITE,
    input=SavePartJobsInput,
    output=JobList,
)
def save_part_jobs(params: SavePartJobsInput, ctx: OpContext):
    return _job_list(JobService.save_part_jobs(params.part_id, saved_job_changes(params.jobs)))


@op(
    name='move_job',
    description='Move a job to another part, e.g. to combine jobs that are '
                'machined from the same piece of stock.',
    kind=OpKind.WRITE,
    input=MoveJobInput,
    output=Job,
)
def move_job(params: MoveJobInput, ctx: OpContext):
    return JobService.move(params.job_id, params.part_id)


@op(
    name='reorder_jobs',
    description="Set the order a part's jobs are run in.",
    kind=OpKind.WRITE,
    input=ReorderJobsInput,
    output=JobList,
)
def reorder_jobs(params: ReorderJobsInput, ctx: OpContext):
    return _job_list(JobService.reorder(params.part_id, params.job_ids))


@op(
    name='delete_job',
    description='Permanently delete a job and its operations.',
    kind=OpKind.DESTRUCTIVE,
    input=JobRef,
    output=JobDeleted,
)
def delete_job(params: JobRef, ctx: OpContext):
    if not JobService.delete(params.job_id):
        raise OpNotFound('Job not found')
    return {'job_id': params.job_id}


def _job_list(part) -> dict:
    return {'part_id': part.id, 'version': part.version, 'jobs': part.jobs}
