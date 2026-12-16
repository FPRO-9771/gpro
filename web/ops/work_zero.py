"""Work zero ops: where it has been set, and the saved places it can be set at.

Positions are the machine's own coordinates. No op here moves anything or sets
a zero: a page passes the numbers to the agent on the shop laptop.
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from machine.report import WorkZero
from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.work_zero_service import WorkZeroService

PlaceKind = Literal['zero', 'tool_change', 'check']


# --- Shapes ---

class WorkZeroInput(WorkZero, OpInput):
    """The agent's record, exactly as ``machine/report.py`` defines it."""


class Recorded(OpOutput):
    recorded: bool


class PartZeroInput(OpInput):
    part_id: str = Field(description='The part.')


class KnownZero(WorkZero, OpOutput):
    job_name: Optional[str] = None      # None if no job was loaded, or it is deleted


class PartZero(OpOutput):
    zero: Optional[KnownZero]           # None if none has been set for this part


class Place(OpOutput):
    place_id: int
    name: str
    kind: str
    x: float
    y: float
    saved_at: datetime
    saved_by: Optional[str]


class PlaceList(OpOutput):
    places: List[Place]


class SavePlaceInput(OpInput):
    name: str = Field(max_length=100, description='What to call it, e.g. "Tube fence, left".')
    kind: PlaceKind = Field(
        description="What it is for. 'zero': the corner of a piece of stock sits here. "
                    "'tool_change': where the spindle goes for a change of bit. 'check': "
                    'a mark on the table, to see that the home switches have not moved. '
                    'There is one of each of the last two: saving again moves it.')
    x: float = Field(description='Machine X, inches, with the bit over the spot.')
    y: float = Field(description='Machine Y, inches.')
    place_id: Optional[int] = Field(
        default=None, description='A saved place to move here. Leave out for a new one.')
    agent_id: Optional[str] = Field(
        default=None, max_length=64, description='The agent whose machine it was measured on.')


class RenamePlaceInput(OpInput):
    place_id: int = Field(description='The place.')
    name: str = Field(max_length=100, description='Its new name.')


class PlaceIdInput(OpInput):
    place_id: int = Field(description='The place.')


class Deleted(OpOutput):
    deleted: bool


# --- The record ---

@op(
    name='record_work_zero',
    description='Record where work zero was set on the machine. Called by the machine '
                'agent, with the machine key. Safe to send twice, or late.',
    kind=OpKind.WRITE,
    input=WorkZeroInput,
    output=Recorded,
)
def record_work_zero(params: WorkZeroInput, ctx: OpContext):
    WorkZeroService.record(params)
    return {'recorded': True}


@op(
    name='get_part_zero',
    description="Where work zero was last set for a part, in the machine's coordinates: "
                'when, how, and for which job.',
    kind=OpKind.READ,
    input=PartZeroInput,
    output=PartZero,
)
def get_part_zero(params: PartZeroInput, ctx: OpContext):
    return {'zero': WorkZeroService.of_part(params.part_id)}


# --- Saved places ---

@op(
    name='list_machine_places',
    description="The saved places on the machine's table: where stock can sit, the tool "
                'change place, and the check mark.',
    kind=OpKind.READ,
    input=NoInput,
    output=PlaceList,
)
def list_machine_places(params: NoInput, ctx: OpContext):
    return {'places': [WorkZeroService.described(p) for p in WorkZeroService.places()]}


@op(
    name='save_machine_place',
    description='Save where the bit is now as a named place, or move a saved place here.',
    kind=OpKind.WRITE,
    input=SavePlaceInput,
    output=Place,
    mentor_only=True,
)
def save_machine_place(params: SavePlaceInput, ctx: OpContext):
    return WorkZeroService.described(
        WorkZeroService.save_place(**params.model_dump(), user_id=ctx.user_id))


@op(
    name='rename_machine_place',
    description='Give a saved place another name.',
    kind=OpKind.WRITE,
    input=RenamePlaceInput,
    output=Place,
    mentor_only=True,
)
def rename_machine_place(params: RenamePlaceInput, ctx: OpContext):
    return WorkZeroService.described(WorkZeroService.rename_place(params.place_id, params.name))


@op(
    name='delete_machine_place',
    description='Delete a saved place. Zeros already set from it are not changed.',
    kind=OpKind.DESTRUCTIVE,
    input=PlaceIdInput,
    output=Deleted,
    mentor_only=True,
)
def delete_machine_place(params: PlaceIdInput, ctx: OpContext):
    WorkZeroService.delete_place(params.place_id)
    return {'deleted': True}
