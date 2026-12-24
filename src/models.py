"""Shared dataclasses for G-code generation modules."""
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class Point:
    """A 2D coordinate point."""
    x: float
    y: float


@dataclass(frozen=True)
class Source:
    """Where a line of a program came from: the operation that wrote it and,
    for a hole, circle or hexagon, its point. A path names no point."""
    operation_id: str
    point_id: Optional[str] = None

    @staticmethod
    def of(item: Optional[Dict]) -> Optional['Source']:
        """The source an engine item carries ('operation_id', 'point_id'), if it has one."""
        if not item or not item.get('operation_id'):
            return None
        return Source(item['operation_id'], item.get('point_id'))

    @staticmethod
    def keys(item: Dict) -> Dict:
        """An item's source as the keys it is carried in, to pass on to what is made from it."""
        return {key: item[key] for key in ('operation_id', 'point_id') if item.get(key)}


@dataclass
class GCodeParams:
    """G-code generation parameters for a specific material/tool combination."""
    spindle_speed: int
    feed_rate: float       # inches/min
    plunge_rate: float     # inches/min
    material_depth: float  # inches (thickness or wall_thickness)

    # Drill-specific
    pecking_depth: Optional[float] = None  # inches per peck

    # End mill-specific
    pass_depth: Optional[float] = None     # inches per pass


@dataclass
class CircleCut:
    """A circular cut operation."""
    center: Point
    diameter: float


@dataclass
class HexCut:
    """A hexagonal cut operation."""
    center: Point
    flat_to_flat: float


@dataclass
class LineCutPoint:
    """A point in a line cut path."""
    x: float
    y: float
    line_type: str  # 'start', 'straight', 'arc'
    arc_center_x: Optional[float] = None
    arc_center_y: Optional[float] = None
    arc_direction: Optional[str] = None  # 'cw', 'ccw', or None for auto-detect


@dataclass
class LineCut:
    """A line cut operation (path of connected segments)."""
    points: List[LineCutPoint]
