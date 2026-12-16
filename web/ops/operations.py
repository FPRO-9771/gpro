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
    id: Optional[str] = Field(
        default=None, description='Stable id of this point. Leave out for a new point.')
    x: float = Field(description='X in inches.')
    y: float = Field(description='Y in inches.')


class SinglePoint(_Point):
    """One hole, or the centre of one circle or hexagon."""
    type: Literal['single'] = Field(description="'single': one place.")


class LinearPatternPoint(_Point):
    """A row of evenly spaced places, starting at x, y."""
    type: Literal['linear'] = Field(description="'linear': a row of places starting at x, y.")
    axis: PatternAxis = Field(description="Direction the row runs from x, y: 'x+', 'x-', 'y+' or 'y-'.")
    spacing: float = Field(gt=0, description='Distance between places, in inches.')
    count: int = Field(ge=1, description='Number of places in the row.')


class GridPatternPoint(_Point):
    """A grid of evenly spaced places, starting at x, y and growing in +X and +Y."""
    type: Literal['grid'] = Field(description="'grid': rows and columns starting at x, y.")
    x_spacing: float = Field(gt=0, description='Distance between columns, in inches.')
    y_spacing: float = Field(gt=0, description='Distance between rows, in inches.')
    x_count: int = Field(ge=1, description='Number of columns.')
    y_count: int = Field(ge=1, description='Number of rows.')


class StraightPoint(_Point):
    """A path vertex reached by a straight move. The first point of a path is its start."""
    type: Literal['straight'] = Field(description="'straight': a straight move to x, y.")
    corner_radius: Optional[float] = Field(
        default=None, ge=0,
        description='Rounds the corner at this point with an arc of this radius, in inches, '
                    'that meets both lines smoothly: give the sharp corner as x, y and the '
                    'geometry is worked out. Only between two straight moves. On a closed '
                    'path, set it on the last point to round the corner where the path '
                    'closes. Null or 0 leaves the corner sharp.')


class ArcPoint(_Point):
    """A path vertex reached by an arc from the previous point. Give its radius
    and direction. (Its centre may be given instead; it is saved as a radius.)
    For a rounded corner use a straight point's corner_radius instead."""
    type: Literal['arc'] = Field(description="'arc': an arc from the previous point to x, y.")
    radius: Optional[float] = Field(
        default=None, gt=0,
        description='Radius of the arc, in inches: at least half the distance between its '
                    'ends. Needs direction.')
    direction: Optional[Literal['cw', 'ccw']] = Field(
        default=None,
        description="The way the tool travels: 'cw' (clockwise) or 'ccw'. Required with "
                    'radius. With a centre, leave out to work it out from the points; a '
                    'half circle needs it set.')
    long_way: bool = Field(
        default=False,
        description='With radius: true for the arc that is more than half a circle.')
    center_x: Optional[float] = Field(
        default=None, description='Instead of radius: X of the arc centre, in inches.')
    center_y: Optional[float] = Field(
        default=None, description='Instead of radius: Y of the arc centre, in inches.')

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

class LeadIn(_Shape):
    """How the tool enters the material for one operation, instead of the shop default."""
    type: Literal['trace', 'ramp', 'none'] = Field(
        description="'trace' (go down while following the line of the cut itself), "
                    "'ramp' (slope down in a straight line from beside the cut) or "
                    "'none' (plunge).")
    approach_angle: float = Field(
        default=90, ge=0, le=360,
        description='Side the tool enters from, in degrees: 0 top, 90 right, 180 bottom, '
                    '270 left. For a trace, where on a circle or hexagon the cut starts; '
                    'a traced path always starts at its first point.')


class LinePattern(_Shape):
    """Repeats a whole path at even spacing."""
    axis: PatternAxis = Field(description="Direction the copies run: 'x+', 'x-', 'y+' or 'y-'.")
    spacing: float = Field(gt=0, description='Distance between copies, in inches.')
    count: int = Field(ge=1, description='Number of paths, including the first.')


class _Operation(_Shape):
    id: Optional[str] = Field(
        default=None, description='Stable id of this operation. Leave out for a new operation.')
    label: str = Field(default='', description='Name students give it, e.g. "Mounting holes".')


class _CutOperation(_Operation):
    hold_time: float = Field(
        default=0, ge=0, description='Seconds to dwell at the start of the cut. Usually 0.')
    depth: Optional[float] = Field(
        default=None, gt=0,
        description='How deep to cut, in inches, for a counterbore or pocket that stops '
                    'part-way. No deeper than the material is thick. Null cuts through '
                    'the material.')


# --- Operations ---

class DrillOperation(_Operation):
    """Drilled holes."""
    type: Literal['drill'] = Field(description="'drill': drilled holes. Drill jobs only.")
    points: List[DrillPoint] = Field(
        default_factory=list, description='The holes: single points, rows or grids.')


class CircleOperation(_CutOperation):
    """Milled circles of one diameter."""
    type: Literal['circle'] = Field(description="'circle': milled circles. Cut jobs only.")
    diameter: float = Field(gt=0, description='Finished diameter in inches.')
    compensation: Compensation = Field(
        default='interior',
        description="Which side of the line the tool runs: 'interior' for a hole, "
                    "'exterior' to keep the disc, 'none' to run on the line.")
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Entry for this operation. Null uses the shop default.')
    points: List[CentrePoint] = Field(
        default_factory=list, description='The centres: single points or rows.')


class HexagonOperation(_CutOperation):
    """Milled point-up hexagons of one size."""
    type: Literal['hexagon'] = Field(
        description="'hexagon': milled point-up hexagons. Cut jobs only.")
    flat_to_flat: float = Field(gt=0, description='Distance across the flats, in inches.')
    compensation: Compensation = Field(
        default='interior',
        description="Which side of the line the tool runs: 'interior' for a hole, "
                    "'exterior' to keep the hexagon, 'none' to run on the line.")
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Entry for this operation. Null uses the shop default.')
    points: List[CentrePoint] = Field(
        default_factory=list, description='The centres: single points or rows.')


class LineOperation(_CutOperation):
    """One milled path of straight moves and arcs. For a rounded corner, give a
    straight point a corner_radius rather than working out an arc."""
    type: Literal['line'] = Field(description="'line': one milled path. Cut jobs only.")
    compensation: Compensation = Field(
        default='none',
        description="Which side of the path the tool runs: 'interior' or 'exterior' "
                    "for a closed path, 'none' to run on the line.")
    lead_in: Optional[LeadIn] = Field(
        default=None, description='Entry for this operation. Null uses the shop default.')
    pattern: Optional[LinePattern] = Field(
        default=None, description='Repeat the whole path at even spacing. Null for one path.')
    points: List[PathPoint] = Field(
        default_factory=list,
        description='The path, in order. The first point is the start; to close '
                    'the path, end on the start point.')


Operation = Annotated[
    Union[DrillOperation, CircleOperation, HexagonOperation, LineOperation],
    Field(discriminator='type')]

OPERATION_LIST = TypeAdapter(List[Operation])


def dump_operations(operations: Optional[List[BaseModel]]) -> Optional[List[dict]]:
    """Validated operations as the plain dicts that are stored on a job."""
    if operations is None:
        return None
    return [operation.model_dump() for operation in operations]
