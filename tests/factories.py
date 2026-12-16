"""Builders for the operations stored on a job, for use in tests.

Each returns the plain dict a caller would send. ``stored()`` gives a list of
them the ids and defaults they have once saved.
"""
from typing import Dict, List

from web.ops.operations import OPERATION_LIST, dump_operations
from web.services.operation_service import OperationService


def single(x: float, y: float) -> Dict:
    return {'type': 'single', 'x': x, 'y': y}


def linear(x: float, y: float, axis: str, spacing: float, count: int) -> Dict:
    return {'type': 'linear', 'x': x, 'y': y, 'axis': axis, 'spacing': spacing, 'count': count}


def grid(x: float, y: float, x_spacing: float, y_spacing: float,
         x_count: int, y_count: int) -> Dict:
    return {'type': 'grid', 'x': x, 'y': y, 'x_spacing': x_spacing, 'y_spacing': y_spacing,
            'x_count': x_count, 'y_count': y_count}


def straight(x: float, y: float, corner_radius: float = None) -> Dict:
    return {'type': 'straight', 'x': x, 'y': y, 'corner_radius': corner_radius}


def arc(x: float, y: float, center_x: float, center_y: float, direction: str = None) -> Dict:
    return {'type': 'arc', 'x': x, 'y': y, 'center_x': center_x, 'center_y': center_y,
            'direction': direction}


def arc_r(x: float, y: float, radius: float, direction: str, long_way: bool = False) -> Dict:
    """An arc given by its radius, as arcs are stored."""
    return {'type': 'arc', 'x': x, 'y': y, 'radius': radius, 'direction': direction,
            'long_way': long_way}


def drill(*points: Dict, **settings) -> Dict:
    return {'type': 'drill', 'points': list(points), **settings}


def circle(diameter: float, *points: Dict, **settings) -> Dict:
    return {'type': 'circle', 'diameter': diameter, 'points': list(points), **settings}


def hexagon(flat_to_flat: float, *points: Dict, **settings) -> Dict:
    return {'type': 'hexagon', 'flat_to_flat': flat_to_flat, 'points': list(points), **settings}


def line(*points: Dict, **settings) -> Dict:
    return {'type': 'line', 'points': list(points), **settings}


def stored(operations: List[Dict], job_type: str) -> List[Dict]:
    """Operations as they are stored on a job: validated, with ids and defaults."""
    validated = OPERATION_LIST.validate_python(operations)
    return OperationService.normalize(dump_operations(validated), job_type)
