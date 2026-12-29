"""Tubes: a rectangular tube has four sides, and each is cut by itself.

How a tube is described (plans/tubes.md):

- X runs along the tube from the end on the stop. Y runs across the side that
  is up, from the fence. That is so on every side.
- Sides 1 and 3 are the material's ``outer_width`` across; 2 and 4 are its
  ``outer_height``.
- The side that was against the fence comes up next, so on every side Y = 0
  is the edge it shares with the next side.
- That is how a tube is described, whichever way it lies on the machine. If it
  lies along the machine's Y (``Part.tube_axis``) the finished G-code is turned
  (src/utils/placement.py): the far edge is then at the fence, on the left.
- Every side has an answer. A side with jobs has its own cuts (``CUTS``). One
  without is ``NONE`` (no cuts), ``SAME`` (the opposite side's cuts, mirrored
  across the face) or not yet decided (``None``).

A side that is the same as its opposite has no jobs of its own: ``run_jobs``
makes them from the opposite side's each time they are drawn or generated.
"""
from types import SimpleNamespace
from typing import Dict, List, Optional

from src.constants import JOB_TYPE_CUT, MATERIAL_FORM_TUBE, TOOL_TYPE_DRILL
from web.extensions import db
from web.models import Job, Part, Tool
from web.services.errors import InvalidError, NotFoundError
from web.services.operation_service import OperationService
from web.services.part_service import PartService

SIDES = (1, 2, 3, 4)
CUTS, NONE, SAME = 'cuts', 'none', 'same'
CUT_OFF_LABEL = 'Cut off at {x:g}"'


class TubeService:

    @staticmethod
    def is_tube(part: Part) -> bool:
        return bool(part.material and part.material.form == MATERIAL_FORM_TUBE)

    @staticmethod
    def opposite(side: int) -> int:
        return (side + 1) % 4 + 1

    @staticmethod
    def face_width(part: Part, side: Optional[int]) -> float:
        """How far across a side is, in inches."""
        material = part.material
        return material.outer_height if side in (2, 4) else material.outer_width

    @staticmethod
    def job_side(job) -> Optional[int]:
        """The side of the tube a job is cut on. None if its part is not a tube."""
        return (job.tube_side or 1) if TubeService.is_tube(job.part) else None

    @staticmethod
    def axis(part: Part) -> Optional[str]:
        """The machine axis a tube lies along, 'x' or 'y'. None if the part is not a tube."""
        return part.tube_axis if TubeService.is_tube(part) else None

    @staticmethod
    def sides(part: Part, jobs: Optional[List] = None) -> List[Dict]:
        """
        The four sides of a tube part, or an empty list for any other part.

        Args:
            jobs: The part's jobs, if not the saved ones (unsaved changes)

        Returns:
            For each side a dict: 'side', 'width', 'opposite', 'job_count' and
            'answer': 'cuts', 'none', 'same' or None if nothing is decided
        """
        if not TubeService.is_tube(part):
            return []
        jobs = part.jobs if jobs is None else jobs
        stored = part.tube_sides or {}
        result = []
        for side in SIDES:
            count = sum(1 for job in jobs if (job.tube_side or 1) == side)
            result.append({
                'side': side, 'width': TubeService.face_width(part, side),
                'opposite': TubeService.opposite(side), 'job_count': count,
                'answer': CUTS if count else stored.get(str(side)),
            })
        return result

    @staticmethod
    def set_side(part_id: str, side: int, answer: Optional[str]) -> Part:
        """
        Decide what a side with no jobs is: 'none', 'same', or None to leave
        it undecided. A side gets its own cuts by having a job put on it.
        """
        part = PartService.require(part_id)
        if not TubeService.is_tube(part):
            raise InvalidError('Only a tube has sides')
        sides = {entry['side']: entry for entry in TubeService.sides(part)}
        if side not in sides:
            raise InvalidError('A tube has sides 1 to 4')
        if answer not in (NONE, SAME, None):
            raise InvalidError("A side with no jobs is 'none', 'same' or not decided")
        if sides[side]['job_count']:
            raise InvalidError(
                f'Side {side} has jobs. Delete them, or move them to another side, first')
        other = sides[sides[side]['opposite']]
        if answer == SAME and other['answer'] in (SAME, NONE):
            raise InvalidError(
                f"Side {side} can't be the same as side {other['side']}, which has no cuts of its own")

        stored = {key: value for key, value in (part.tube_sides or {}).items() if key != str(side)}
        if answer:
            stored[str(side)] = answer
        part.tube_sides = stored
        PartService.touch(part)
        db.session.commit()
        return part

    @staticmethod
    def run_jobs(part: Part, jobs: Optional[List] = None) -> List:
        """
        A part's jobs in the order they are run, each with its ``run_number``.

        On a tube that is side by side, and a side that is the same as its
        opposite gets that side's jobs, mirrored: copies with ``mirror_of``
        set to the job each comes from. They have what drawing and generating
        read of a Job, and are never saved.

        Args:
            jobs: The part's jobs, if not the saved ones (unsaved changes)
        """
        jobs = list(part.jobs if jobs is None else jobs)
        if TubeService.is_tube(part):
            by_side = {side: [job for job in jobs if (job.tube_side or 1) == side] for side in SIDES}
            jobs = []
            for entry in TubeService.sides(part, [job for group in by_side.values() for job in group]):
                if entry['answer'] == SAME:
                    jobs += [TubeService._mirrored(job, entry['side'], entry['width'])
                             for job in by_side[entry['opposite']]]
                else:
                    jobs += by_side[entry['side']]
        for number, job in enumerate(jobs, start=1):
            job.run_number = number
        return jobs

    @staticmethod
    def _mirrored(job, side: int, width: float) -> SimpleNamespace:
        return SimpleNamespace(
            id=job.id, mirror_of=job, part=job.part, name=job.name, job_type=job.job_type,
            position=job.position, tool_id=job.tool_id, tool=job.tool, tube_side=side,
            operations=OperationService.mirror(job.operations, width))

    @staticmethod
    def cut_off(part_id: str, x: float, keep: str, tool_id: Optional[int] = None) -> Part:
        """
        Cut the tube through at ``x``: one straight cut across each of the four
        sides, one wall deep. They are ordinary operations afterwards.

        A side that is the same as its opposite gets its cut from there. Any
        other side gets the cut in its first cut job, or in a new one.

        Args:
            keep: Which piece is wanted, so the tool's width comes off the
                other: 'start' (from the stop to x) or 'end' (from x on)
            tool_id: The end mill for cut jobs that have to be made
        """
        part = PartService.require(part_id)
        if not TubeService.is_tube(part):
            raise InvalidError('Only a tube can be cut off')
        if keep not in ('start', 'end'):
            raise InvalidError("keep is 'start' or 'end'")
        if x <= 0 or (part.working_length and x > part.working_length):
            raise InvalidError('The cut has to be along the length of the tube')
        if tool_id is not None:
            tool = Tool.query.get(tool_id)
            if not tool:
                raise NotFoundError('Tool')
            if tool.tool_type == TOOL_TYPE_DRILL:
                raise InvalidError('A cut job needs an end mill')

        sides = TubeService.sides(part)
        for entry in sides:
            if entry['answer'] == SAME:
                continue
            side = entry['side']
            job = next((job for job in part.jobs
                        if job.tube_side == side and job.job_type == JOB_TYPE_CUT), None)
            if not job:
                existing = next((job for job in part.jobs if job.job_type == JOB_TYPE_CUT), None)
                job = Job(
                    name='Cut off', job_type=JOB_TYPE_CUT, operations=[], tube_side=side,
                    tool_id=tool_id if tool_id is not None else existing.tool_id if existing else None,
                    position=len(part.jobs))
                part.jobs.append(job)
            # The tool travels from the fence to the far edge. With nothing
            # inside the line, 'exterior' is to the right of the way it goes:
            # the side away from the stop
            cut = {
                'type': 'line', 'label': CUT_OFF_LABEL.format(x=x),
                'compensation': 'exterior' if keep == 'start' else 'interior',
                'hold_time': 0, 'depth': None, 'lead_in': None, 'pattern': None,
                'points': [{'type': 'straight', 'x': x, 'y': 0},
                           {'type': 'straight', 'x': x, 'y': entry['width']}],
            }
            job.operations = OperationService.normalize([*job.operations, cut], JOB_TYPE_CUT)

        PartService.settle_sides(part)
        PartService.touch(part)
        db.session.commit()
        db.session.refresh(part)
        return part
