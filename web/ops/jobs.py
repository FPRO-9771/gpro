"""Job ops: read, create, edit, move, reorder and delete the jobs of a part."""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from web.ops.core import OpContext, OpInput, OpKind, OpNotFound, OpOutput, op, require
from web.ops.operations import JobType, Operation, dump_operations
from web.services.job_service import JobService
from web.services.operation_service import OperationService

_TUBE_SIDE_HELP = (
    'Tubes only: the side this job cuts. 1 and 3 are the wide sides. Default: 1.')

_OPERATIONS_HELP = (
    'Drill jobs: drill. Cut jobs: circle, hexagon and line, run in that order. '
    'Keep the ids of what stays; leave them out of what is new.'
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
    tube_side: Optional[int] = None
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
    job_id: str = Field(description='Job id.')


class JobFields(BaseModel):
    """What can be changed on a job, listed once for update_job and save_part_jobs."""
    name: str = Field(default=None, min_length=1, max_length=200, description='Job name.')
    tool_id: Optional[int] = Field(
        default=None,
        description='From list_tools: a drill or an end mill, to suit job_type. Null for none.')
    tube_side: Optional[int] = Field(default=None, ge=1, le=4, description=_TUBE_SIDE_HELP)

    def changes(self, exclude: set) -> dict:
        """The fields that were sent, with operations as the dicts a job stores."""
        changes = self.model_dump(exclude_unset=True, exclude=exclude | {'operations'})
        if 'operations' in self.model_fields_set:
            changes['operations'] = dump_operations(self.operations)
        return changes


class CreateJobInput(OpInput):
    part_id: str = Field(description='The part to add it to.')
    name: Optional[str] = Field(
        default=None, min_length=1, max_length=200,
        description='Default: "Drill", "Cut" or "<name> (Copy)".')
    job_type: Optional[JobType] = Field(
        default=None,
        description='Drilled holes, or milled shapes. Needed unless copying; fixed once made.')
    tool_id: Optional[int] = Field(
        default=None,
        description='From list_tools: a drill or an end mill, to suit job_type.')
    copy_from_job_id: Optional[str] = Field(
        default=None,
        description='A job of this part to copy, instead of starting empty.')
    tube_side: Optional[int] = Field(default=None, ge=1, le=4, description=_TUBE_SIDE_HELP)


class UpdateJobInput(JobFields, OpInput):
    """Only the fields that are sent are changed."""
    job_id: str = Field(description='Job id.')
    operations: List[Operation] = Field(
        default=None, description="Replaces all of the job's operations. " + _OPERATIONS_HELP)


class SavedJob(JobFields, OpInput):
    """One job in save_part_jobs. Fields other than operations are changed only if sent."""
    job_id: str = Field(description='Job id.')
    operations: List[Operation] = Field(
        description="Replaces all of the job's operations. " + _OPERATIONS_HELP)


def saved_job_changes(jobs: List[SavedJob]) -> List[dict]:
    """Jobs sent as SavedJob, as JobService takes them."""
    return [{'job_id': job.job_id, **job.changes(exclude={'job_id'})} for job in jobs]


class SavePartJobsInput(OpInput):
    part_id: str = Field(description='Part id.')
    jobs: List[SavedJob] = Field(
        description='Every job of the part, once each, in run order.')


class MoveJobInput(OpInput):
    job_id: str = Field(description='The job to move.')
    part_id: str = Field(description='The part to move it to.')


class ReorderJobsInput(OpInput):
    part_id: str = Field(description='Part id.')
    job_ids: List[str] = Field(
        description='Every job of the part, once each, in the new order.')


# --- Ops ---

@op(
    name='get_job',
    description='Get a job with its operations.',
    kind=OpKind.READ,
    input=JobRef,
    output=Job,
)
def get_job(params: JobRef, ctx: OpContext):
    return require(JobService.get(params.job_id), 'Job')


@op(
    name='create_job',
    description="Add a job, last in the part's run order: empty with a job_type, "
                'or a copy.',
    kind=OpKind.WRITE,
    input=CreateJobInput,
    output=Job,
)
def create_job(params: CreateJobInput, ctx: OpContext):
    return JobService.create(params.part_id, params.model_dump(exclude={'part_id'}))


@op(
    name='update_job',
    description='Change a job. Only the fields sent change; sending operations '
                'replaces them all. Lengths are inches.',
    kind=OpKind.WRITE,
    input=UpdateJobInput,
    output=Job,
)
def update_job(params: UpdateJobInput, ctx: OpContext):
    return JobService.update(params.job_id, params.changes(exclude={'job_id'}))


@op(
    name='save_part_jobs',
    description="Save all of a part's jobs at once: order, settings and "
                'operations. All are saved or none. Lengths are inches.',
    kind=OpKind.WRITE,
    input=SavePartJobsInput,
    output=JobList,
)
def save_part_jobs(params: SavePartJobsInput, ctx: OpContext):
    return _job_list(JobService.save_part_jobs(params.part_id, saved_job_changes(params.jobs)))


@op(
    name='move_job',
    description='Move a job to another part, last in its run order.',
    kind=OpKind.WRITE,
    input=MoveJobInput,
    output=Job,
)
def move_job(params: MoveJobInput, ctx: OpContext):
    return JobService.move(params.job_id, params.part_id)


@op(
    name='reorder_jobs',
    description="Set the run order of a part's jobs.",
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
