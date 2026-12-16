"""Work zero on the site: the record of each one set, and saved places.

Both are positions in the machine's own coordinates, so they mean the same spot
on the table each time the machine has been homed. Nothing here moves anything:
a page hands the numbers to the agent, on the shop laptop.
"""
from datetime import UTC, datetime
from typing import Dict, List, Optional

from machine.report import WorkZero as ZeroRecord
from web.extensions import db
from web.models import Job, MachinePlace, Part, User, WorkZero
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.machine_service import read_time, stored_time

KIND_ZERO, KIND_TOOL_CHANGE, KIND_CHECK = 'zero', 'tool_change', 'check'
PLACE_KINDS = (KIND_ZERO, KIND_TOOL_CHANGE, KIND_CHECK)
ONE_ONLY = (KIND_TOOL_CHANGE, KIND_CHECK)


class WorkZeroService:

    # --- The record ---

    @staticmethod
    def record(zero: ZeroRecord) -> WorkZero:
        """Keep a zero the agent has set. Told twice, it is kept once."""
        kept = db.session.get(WorkZero, zero.id)
        if kept is not None:
            return kept
        values = zero.model_dump()
        values['set_at'] = stored_time(zero.set_at)
        # A part or job deleted since it was loaded
        if zero.part_id and db.session.get(Part, zero.part_id) is None:
            values['part_id'] = None
        if zero.job_id and db.session.get(Job, zero.job_id) is None:
            values['job_id'] = None
        kept = WorkZero(**values)
        db.session.add(kept)
        db.session.commit()
        return kept

    @staticmethod
    def of_part(part_id: str) -> Optional[Dict]:
        """The part's zero: the newest set with a job of it loaded. By when it was
        set, not when it arrived: one can come late."""
        if db.session.get(Part, part_id) is None:
            raise NotFoundError('Part')
        zero = (WorkZero.query.filter_by(part_id=part_id)
                .order_by(WorkZero.set_at.desc()).first())
        if zero is None:
            return None
        job = db.session.get(Job, zero.job_id) if zero.job_id else None
        fields = {name: getattr(zero, name) for name in ZeroRecord.model_fields}
        return {**fields, 'set_at': read_time(zero.set_at),
                'job_name': job.name if job else None}

    # --- Saved places ---

    @staticmethod
    def places() -> List[MachinePlace]:
        return MachinePlace.query.order_by(MachinePlace.name).all()

    @staticmethod
    def save_place(name: str, kind: str, x: float, y: float, place_id: Optional[int] = None,
                   user_id: Optional[int] = None, agent_id: Optional[str] = None) -> MachinePlace:
        """Save a new place, or move one that exists. There is one tool change
        place and one check mark: saving either again moves it."""
        if kind not in PLACE_KINDS:
            raise InvalidError(f"A place is one of: {', '.join(PLACE_KINDS)}")
        if place_id is not None:
            place = WorkZeroService._place(place_id)
            if place.kind != kind:
                raise InvalidError('A place cannot change what it is for')
        else:
            place = (MachinePlace.query.filter_by(kind=kind).first()
                     if kind in ONE_ONLY else None)
        name = WorkZeroService._free_name(name, place)
        if place is None:
            place = MachinePlace(kind=kind)
            db.session.add(place)
        user = db.session.get(User, user_id) if user_id else None
        place.name, place.x, place.y = name, x, y
        place.saved_at = stored_time(datetime.now(UTC))
        place.saved_by = user.name if user else None
        place.agent_id = agent_id
        db.session.commit()
        return place

    @staticmethod
    def rename_place(place_id: int, name: str) -> MachinePlace:
        place = WorkZeroService._place(place_id)
        place.name = WorkZeroService._free_name(name, place)
        db.session.commit()
        return place

    @staticmethod
    def delete_place(place_id: int) -> None:
        db.session.delete(WorkZeroService._place(place_id))
        db.session.commit()

    @staticmethod
    def described(place: MachinePlace) -> Dict:
        return {'place_id': place.id, 'name': place.name, 'kind': place.kind,
                'x': place.x, 'y': place.y, 'saved_at': read_time(place.saved_at),
                'saved_by': place.saved_by}

    @staticmethod
    def _place(place_id: int) -> MachinePlace:
        place = db.session.get(MachinePlace, place_id)
        if place is None:
            raise NotFoundError('Place')
        return place

    @staticmethod
    def _free_name(name: str, place: Optional[MachinePlace]) -> str:
        """The name, tidied. Two places may not share one: a student picks by it."""
        name = name.strip()
        if not name:
            raise InvalidError('A place needs a name')
        with db.session.no_autoflush:
            other = MachinePlace.query.filter(
                db.func.lower(MachinePlace.name) == name.lower()).first()
        if other is not None and other is not place:
            raise ConflictError(f'There is already a place called {other.name}')
        return name
