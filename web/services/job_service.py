"""Job management service. A job is one setup on a part: one tool, one program."""
from types import SimpleNamespace
from typing import Dict, List, Optional, Tuple

from src.constants import JOB_TYPE_DRILL, TOOL_TYPE_DRILL
from web.extensions import db
from web.models import Job, Part, Tool
from web.services.errors import InvalidError, NotFoundError
from web.services.operation_service import OperationService
from web.services.part_service import PartService

_DEFAULT_NAMES = {'drill': 'Drill', 'cut': 'Cut'}


class JobService:
    """Service for managing the jobs of a part."""

    @staticmethod
    def get(job_id: str) -> Optional[Job]:
        """Get a single job by UUID."""
        return Job.query.get(job_id)

    @staticmethod
    def require(job_id: str) -> Job:
        """Get a single job by UUID, or raise NotFoundError."""
        job = Job.query.get(job_id)
        if not job:
            raise NotFoundError('Job')
        return job

    @staticmethod
    def create(part_id: str, data: Dict) -> Job:
        """
        Add a job to the end of a part.

        With ``copy_from_job_id`` the new job is a copy of another job in the
        same part. Otherwise it is an empty job of ``job_type``.
        """
        part = PartService.require(part_id)
        source_id = data.get('copy_from_job_id')
        if source_id:
            source = JobService.require(source_id)
            if source.part_id != part.id:
                raise InvalidError('A job can only be copied from a job in the same part')
            job = PartService.copy_job(source, data.get('name') or f"{source.name} (Copy)")
        else:
            job_type = data.get('job_type')
            if not job_type:
                raise InvalidError('Give a job_type, or a copy_from_job_id to copy a job')
            JobService._check_tool(job_type, data.get('tool_id'))
            job = Job(
                name=data.get('name') or _DEFAULT_NAMES[job_type],
                job_type=job_type,
                tool_id=data.get('tool_id'),
                operations=[],
                tube_side=data.get('tube_side')
            )

        job.position = len(part.jobs)
        part.jobs.append(job)
        PartService.settle_sides(part)
        PartService.touch(part)
        db.session.commit()
        return job

    @staticmethod
    def update(job_id: str, data: Dict) -> Job:
        """Update the fields of a job that are in ``data``."""
        job = JobService.require(job_id)
        changes = JobService._checked_changes(job, data)
        JobService._apply(job, changes)
        PartService.settle_sides(job.part)
        PartService.touch(job.part)
        db.session.commit()
        return job

    @staticmethod
    def save_part_jobs(part_id: str, jobs: List[Dict]) -> Part:
        """
        Save every job of a part in one step: all are saved, or none are.

        ``jobs`` names each of the part's jobs once, by ``job_id``, in the
        order they are to run, each with the fields to change. Jobs are not
        added or removed here.
        """
        part = PartService.require(part_id)
        for position, (job, changes) in enumerate(JobService._matched_changes(part, jobs)):
            JobService._apply(job, changes)
            job.position = position

        PartService.settle_sides(part)
        PartService.touch(part)
        db.session.commit()
        db.session.refresh(part)
        return part

    @staticmethod
    def drafts(part_id: str, jobs: Optional[List[Dict]] = None) -> Tuple[Part, List]:
        """
        A part and its jobs as ``save_part_jobs(jobs)`` would leave them, without saving.

        For drawing and checking unsaved changes. ``jobs`` is checked as it is
        for a save. With no ``jobs``, the saved jobs are returned. A draft has
        the attributes of a Job that drawing, checking and generating read.
        """
        part = PartService.require(part_id)
        if jobs is None:
            return part, list(part.jobs)

        drafts = []
        matched = JobService._matched_changes(part, jobs)
        for position, (job, changes) in enumerate(matched):
            draft = SimpleNamespace(
                id=job.id, part=part, name=job.name, job_type=job.job_type, position=position,
                tool_id=job.tool_id, operations=job.operations, tube_side=job.tube_side)
            JobService._apply(draft, changes)
            draft.tool = Tool.query.get(draft.tool_id) if draft.tool_id is not None else None
            drafts.append(draft)
        return part, drafts

    @staticmethod
    def delete(job_id: str) -> bool:
        """Delete a job and close the gap in its part's run order."""
        job = Job.query.get(job_id)
        if not job:
            return False

        part = job.part
        part.jobs.remove(job)
        JobService._renumber(part)
        PartService.touch(part)
        db.session.commit()
        return True

    @staticmethod
    def move(job_id: str, part_id: str) -> Job:
        """Move a job to the end of another part."""
        job = JobService.require(job_id)
        target = PartService.require(part_id)
        source = job.part
        if source.id == target.id:
            return job

        position = len(target.jobs)
        job.part = target  # Takes it out of the source's jobs and into the target's
        job.position = position
        job.tube_side = None  # Another piece of stock: on a tube it starts on side 1
        JobService._renumber(source)
        PartService.settle_sides(target)
        PartService.touch(source)
        PartService.touch(target)
        db.session.commit()
        return job

    @staticmethod
    def reorder(part_id: str, job_ids: List[str]) -> Part:
        """Set the run order of a part's jobs. ``job_ids`` names every job once."""
        part = PartService.require(part_id)
        existing = {job.id: job for job in part.jobs}
        if len(set(job_ids)) != len(job_ids) or set(job_ids) != set(existing):
            raise InvalidError("job_ids must name each of the part's jobs exactly once")

        for position, job_id in enumerate(job_ids):
            existing[job_id].position = position
        PartService.touch(part)
        db.session.commit()
        db.session.refresh(part)
        return part

    @staticmethod
    def _matched_changes(part: Part, jobs: List[Dict]) -> List[Tuple[Job, Dict]]:
        """
        Each of a part's jobs with its checked changes, in the order sent.

        ``jobs`` must name every job of the part once, by ``job_id``.
        Everything is checked here, before anything is changed.
        """
        existing = {job.id: job for job in part.jobs}
        sent_ids = [data['job_id'] for data in jobs]
        if len(set(sent_ids)) != len(sent_ids) or set(sent_ids) != set(existing):
            raise InvalidError(
                "The jobs sent don't match the part's jobs. Reload the part and try again.")
        return [
            (existing[data['job_id']], JobService._checked_changes(existing[data['job_id']], data))
            for data in jobs
        ]

    @staticmethod
    def _checked_changes(job: Job, data: Dict) -> Dict:
        """The changes in ``data`` that apply to a job, checked and ready to store."""
        changes = {
            field: data[field]
            for field in ('name', 'tool_id', 'tube_side')
            if field in data
        }
        if 'tool_id' in changes:
            JobService._check_tool(job.job_type, changes['tool_id'])
        if 'operations' in data:
            changes['operations'] = OperationService.normalize(data['operations'], job.job_type)
        return changes

    @staticmethod
    def _apply(job, changes: Dict) -> None:
        for field, value in changes.items():
            setattr(job, field, value)

    @staticmethod
    def _check_tool(job_type: str, tool_id: Optional[int]) -> None:
        """A drill job takes a drill; a cut job takes an end mill."""
        if tool_id is None:
            return
        tool = Tool.query.get(tool_id)
        if not tool:
            raise NotFoundError('Tool')
        if (job_type == JOB_TYPE_DRILL) != (tool.tool_type == TOOL_TYPE_DRILL):
            needed = 'a drill' if job_type == JOB_TYPE_DRILL else 'an end mill'
            raise InvalidError(f'A {job_type} job needs {needed}')

    @staticmethod
    def _renumber(part: Part) -> None:
        """Number a part's jobs 0, 1, 2... in their current order."""
        for position, job in enumerate(part.jobs):
            job.position = position
