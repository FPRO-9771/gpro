"""The shape of a job's operations. Defined here once.

A job holds an ordered list of operations. An operation is a type, the
settings its points share, and a list of points:

    {"id": "op_1a2b3c4d", "type": "circle", "label": "Bearing bores",
     "diameter": 1.125, "compensation": "interior", "hold_time": 0, "depth": null,
     "lead_in": null,
     "points": [{"id": "pt_5e6f7a8b", "type": "single", "x": 2.0, "y": 3.0}]}

These models validate what the browser, the API and MCP send, describe what
comes back, and export the JSON Schema that MCP tool definitions use. Ids are
optional on the way in: anything sent without one is given one when saved.

Which types a job may hold is ``OPERATION_TYPES_BY_JOB_TYPE`` in
``src/constants.py``. Ids, ordering and the conversion to what the G-code
engine takes are in ``web/services/operation_service.py``.

All coordinates and sizes are in inches. This module registers no ops.
"""
from typing import Annotated, List, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

JobType = Literal['drill', 'cut']
Compensation = Literal['interior', 'exterior', 'none']
PatternAxis = Literal['x+', 'x-', 'y+', 'y-']


class _Shape(BaseModel):
    """Base for the pieces of an operation. Unknown fields are rejected."""
    model_config = ConfigDict(extra='forbid')


# --- Points ---

class _Point(_Shape):
    id: Optional[str] = None
    x: float
    y: float


class SinglePoint(_Point):
    """One hole, or the centre of one circle or hexagon."""
    type: Literal['single']


class LinearPatternPoint(_Point):
    """A row of evenly spaced places, starting at x, y."""
    type: Literal['linear'] = Field(description='A row starting at x, y.')
    axis: PatternAxis
    spacing: float = Field(gt=0)
    count: int = Field(ge=1)


class GridPatternPoint(_Point):
    """A grid of evenly spaced places, starting at x, y and growing in +X and +Y."""
    type: Literal['grid'] = Field(description='A grid growing in +X and +Y from x, y.')
    x_spacing: float = Field(gt=0)
    y_spacing: float = Field(gt=0)
    x_count: int = Field(ge=1)
    y_count: int = Field(ge=1)


class StraightPoint(_Point):
    """A path vertex reached by a straight move. The first point of a path is its start."""
    type: Literal['straight'] = Field(description='A straight move to x, y.')
    corner_radius: Optional[float] = Field(
        default=None, ge=0,
        description='Rounds this corner: give the sharp corner as x, y. Only between two '
                    'straight moves. To round where a closed path closes, set it on the '
                    'last point.')


class ArcPoint(_Point):
    """A path vertex reached by an arc from the previous point. Give its radius
    and direction. (Its centre may be given instead; it is saved as a radius.)
    For a rounded corner use a straight point's corner_radius instead."""
    type: Literal['arc'] = Field(
        description='An arc from the previous point to x, y. Give radius and direction.')
    radius: Optional[float] = Field(
        default=None, gt=0,
        description='At least half the distance between its ends.')
    direction: Optional[Literal['cw', 'ccw']] = Field(
        default=None,
        description='The way the tool travels.')
    long_way: bool = Field(
        default=False,
        description='True for more than half a circle.')
    center_x: Optional[float] = Field(
        default=None, description='Centre, instead of radius.')
    center_y: Optional[float] = None

    @model_validator(mode='after')
    def _radius_or_center(self):
        has_center = self.center_x is not None and self.center_y is not None
        if self.radius is not None:
            if self.center_x is not None or self.center_y is not None:
                raise ValueError('An arc has a radius or a centre, not both')
            if self.direction is None:
                raise ValueError("An arc with a radius needs a direction: 'cw' or 'ccw'")
        elif not has_center:
            raise ValueError('An arc needs a radius and direction (or center_x and center_y)')
        return self


DrillPoint = Annotated[
    Union[SinglePoint, LinearPatternPoint, GridPatternPoint], Field(discriminator='type')]
CentrePoint = Annotated[
    Union[SinglePoint, LinearPatternPoint], Field(discriminator='type')]
PathPoint = Annotated[
    Union[StraightPoint, ArcPoint], Field(discriminator='type')]


# --- Shared settings ---

_COMPENSATION_HELP = "'interior' for a hole, 'exterior' to keep the piece, 'none' on the line."


class LeadIn(_Shape):
    """How the tool enters the material for one operation, instead of the shop default."""
    type: Literal['trace', 'ramp', 'none'] = Field(
        description="'trace' goes down along the cut's own line, 'ramp' slopes in from "
                    "beside it, 'none' plunges.")
    approach_angle: float = Field(
        default=90, ge=0, le=360,
        description='Side the tool enters from: 0 top, 90 right, 180 bottom, 270 left. '
                    'A traced path starts at its first point instead.')


class LinePattern(_Shape):
    """Repeats a whole path at even spacing."""
    axis: PatternAxis
    spacing: float = Field(gt=0)
    count: int = Field(ge=1, description='Including the first.')


class _Operation(_Shape):
    id: Optional[str] = None
    label: str = Field(default='', description='E.g. "Mounting holes".')


class _CutOperation(_Operation):
    hold_time: float = Field(
        default=0, ge=0, description='Seconds to dwell at the start.')
    depth: Optional[float] = Field(
        default=None, gt=0,
        description='For a cut that stops part-way. Null cuts through.')


# --- Operations ---

class DrillOperation(_Operation):
    """Drilled holes."""
    type: Literal['drill'] = Field(description='Drilled holes.')
    points: List[DrillPoint] = Field(default_factory=list)


class CircleOperation(_CutOperation):
    """Milled circles of one diameter."""
    type: Literal['circle'] = Field(description='Milled circles.')
    diameter: float = Field(gt=0, description='Finished size.')
    compensation: Compensation = Field(
        default='interior',
        description=_COMPENSATION_HELP)
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Null uses the shop default.')
    points: List[CentrePoint] = Field(default_factory=list, description='The centres.')


class HexagonOperation(_CutOperation):
    """Milled point-up hexagons of one size."""
    type: Literal['hexagon'] = Field(description='Milled hexagons, point-up.')
    flat_to_flat: float = Field(gt=0, description='Finished size across the flats.')
    compensation: Compensation = Field(
        default='interior',
        description=_COMPENSATION_HELP)
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Null uses the shop default.')
    points: List[CentrePoint] = Field(default_factory=list, description='The centres.')


class LineOperation(_CutOperation):
    """One milled path of straight moves and arcs. For a rounded corner, give a
    straight point a corner_radius rather than working out an arc."""
    type: Literal['line'] = Field(description='One milled path.')
    compensation: Compensation = Field(
        default='none',
        description="'interior' and 'exterior' need a closed path.")
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Null uses the shop default.')
    pattern: Optional[LinePattern] = Field(
        default=None, description='Repeats the whole path.')
    points: List[PathPoint] = Field(
        default_factory=list,
        description='The path, in order. To close it, end on the start point.')


Operation = Annotated[
    Union[DrillOperation, CircleOperation, HexagonOperation, LineOperation],
    Field(discriminator='type')]

OPERATION_LIST = TypeAdapter(List[Operation])


def dump_operations(operations: Optional[List[BaseModel]]) -> Optional[List[dict]]:
    """Validated operations as the plain dicts that are stored on a job."""
    if operations is None:
        return None
    return [operation.model_dump() for operation in operations]
