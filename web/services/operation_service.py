"""Working with a job's operations list.

The shape of the list is defined in ``web/ops/operations.py``. Everything here
takes and returns the plain dicts that are stored on a job.
"""
import copy
from typing import Dict, List, Optional, Tuple
import uuid

from src.constants import OPERATION_TYPES_BY_JOB_TYPE
from src.utils.arc_utils import arc_as_radius, arc_center_from_radius
from src.utils.fillet import RADIUS_KEY, RoundedPath, round_corners
from src.utils.tool_compensation import calculate_path_winding, find_tight_corners
from web.services.errors import InvalidError

# How each operation type is named in the four lists the G-code engine takes
_ENGINE_LISTS = {
    'drill': 'drill_holes',
    'circle': 'circular_cuts',
    'hexagon': 'hexagonal_cuts',
    'line': 'line_cuts',
}
# The setting that holds the size of a circle or hexagon
_SIZE_FIELDS = {'circle': 'diameter', 'hexagon': 'flat_to_flat'}
_DEFAULT_COMPENSATION = {'circle': 'interior', 'hexagon': 'interior', 'line': 'none'}
_DEFAULT_LEAD_IN_TYPE = {'circle': 'trace', 'hexagon': 'trace', 'line': 'ramp'}
_LEAD_IN_TYPES = ('trace', 'ramp', 'none')
# What a row's direction, an arc's direction and a tool's side become in a mirror
_MIRRORED = {'y+': 'y-', 'y-': 'y+', 'cw': 'ccw', 'ccw': 'cw',
             'interior': 'exterior', 'exterior': 'interior'}
# Names a lead-in type used to be stored under
_OLD_LEAD_IN_TYPES = {'helical': 'trace'}


class OperationService:
    """Ids, ordering and conversions for a job's operations."""

    @staticmethod
    def new_id(prefix: str) -> str:
        """A new operation ('op') or point ('pt') id."""
        return f'{prefix}_{uuid.uuid4().hex[:8]}'

    @staticmethod
    def normalize(operations: List[Dict], job_type: str) -> List[Dict]:
        """
        Make validated operations ready to store on a job of ``job_type``.

        Gives an id to every operation and point that has none (or repeats
        one), turns arcs given by a centre into arcs given by a radius
        (``arcs_by_radius``), and puts the operations in the order they run: the order given,
        except that a cut job runs all circles, then hexagons, then lines.

        Raises InvalidError if an operation's type doesn't belong in the job.
        """
        allowed = OPERATION_TYPES_BY_JOB_TYPE[job_type]
        seen_ids = set()

        def unique_id(current, prefix):
            if not current or current in seen_ids:
                current = OperationService.new_id(prefix)
            seen_ids.add(current)
            return current

        result = []
        for operation in operations:
            if operation['type'] not in allowed:
                raise InvalidError(
                    f"A {job_type} job can't hold a {operation['type']} operation "
                    f"(allowed: {', '.join(allowed)})")
            operation = copy.deepcopy(operation)
            operation['id'] = unique_id(operation.get('id'), 'op')
            for point in operation['points']:
                point['id'] = unique_id(point.get('id'), 'pt')
            result.append(OperationService._arcs_by_radius(operation))

        result.sort(key=lambda operation: allowed.index(operation['type']))
        return result

    @staticmethod
    def arcs_by_radius(operations: List[Dict]) -> List[Dict]:
        """
        Operations with every arc given by its radius, direction and long_way.

        An arc used to be stored by its centre, and may still be sent that
        way. One whose centre is not the same distance from both its ends has
        no radius: it is left as it is, for validation to report.
        """
        return [OperationService._arcs_by_radius(copy.deepcopy(operation)) for operation in operations or []]

    @staticmethod
    def _arcs_by_radius(operation: Dict) -> Dict:
        """Change the arcs of one operation, in place, to be given by radius."""
        if operation.get('type') != 'line':
            return operation
        points = operation.get('points') or []
        for previous, point in zip(points, points[1:]):
            if point.get('type') != 'arc' or point.get('radius') is not None:
                continue
            if point.get('center_x') is None or point.get('center_y') is None:
                continue
            as_radius = arc_as_radius(
                (previous['x'], previous['y']), (point['x'], point['y']),
                (point['center_x'], point['center_y']), point.get('direction'))
            if as_radius:
                point['radius'], point['direction'], point['long_way'] = as_radius
                point['center_x'] = point['center_y'] = None
        return operation

    @staticmethod
    def copy(operations: List[Dict]) -> List[Dict]:
        """A deep copy of operations with new ids, for a duplicated job."""
        copied = copy.deepcopy(operations or [])
        for operation in copied:
            operation['id'] = OperationService.new_id('op')
            for point in operation['points']:
                point['id'] = OperationService.new_id('pt')
        return copied

    @staticmethod
    def mirror(operations: List[Dict], width: float) -> List[Dict]:
        """
        Operations as they are on the opposite side of a tube: the same along
        X, and as far from the far edge as they were from Y = 0.

        The copy keeps every id, so a mirrored shape can be traced to the
        operation and point it comes from.

        Args:
            width: How wide the face is, in inches
        """
        def across(y: float) -> float:
            return round(width - y, 6)

        mirrored = copy.deepcopy(operations or [])
        for operation in mirrored:
            if operation['type'] == 'line':
                # A path with no inside (a straight line) has the tool to one
                # side of the way it travels, and a mirror swaps the sides
                winding = calculate_path_winding(OperationService._rounded_path(operation).points)
                if abs(winding) < 1e-9:
                    side = operation.get('compensation', 'none')
                    operation['compensation'] = _MIRRORED.get(side, side)
                pattern = operation.get('pattern')
                if pattern:
                    pattern['axis'] = _MIRRORED.get(pattern['axis'], pattern['axis'])
            lead_in = operation.get('lead_in')
            if lead_in:
                lead_in['approach_angle'] = (180 - lead_in['approach_angle']) % 360
            for point in operation['points']:
                if point['type'] == 'grid':
                    # A grid grows in +Y, so it starts from what was its last row
                    point['y'] = across(point['y'] + point['y_spacing'] * (point['y_count'] - 1))
                    continue
                point['y'] = across(point['y'])
                if point['type'] == 'linear':
                    point['axis'] = _MIRRORED.get(point['axis'], point['axis'])
                elif point['type'] == 'arc':
                    if point.get('direction'):
                        point['direction'] = _MIRRORED[point['direction']]
                    if point.get('center_y') is not None:
                        point['center_y'] = across(point['center_y'])
        return mirrored

    # --- The G-code engine's shape ---
    #
    # The engine (src/) takes four lists, one per operation type, in which
    # every hole, circle and hexagon is its own item and the first point of a
    # path has line_type 'start'. It is also the shape projects were stored in
    # before parts and jobs, so the two conversions below are what the
    # migration uses.

    @staticmethod
    def to_engine(operations: List[Dict]) -> Dict[str, List[Dict]]:
        """Flatten a job's operations into the four lists the engine takes."""
        engine = {name: [] for name in _ENGINE_LISTS.values()}
        for operation in operations or []:
            kind = operation['type']
            if kind == 'line':
                items = [OperationService._line_to_engine(operation)]
            else:
                items = [OperationService._point_to_engine(operation, point)
                         for point in operation['points']]
            engine[_ENGINE_LISTS[kind]].extend(items)
        return engine

    @staticmethod
    def _point_to_engine(operation: Dict, point: Dict) -> Dict:
        """One hole, circle or hexagon (or a row or grid of them) for the engine."""
        kind = operation['type']
        # The engine names a drill position x, y and a cut position center_x, center_y
        at = '' if kind == 'drill' else 'center_'
        item = {'id': point['id']}
        if point['type'] == 'single':
            item.update({'type': 'single', f'{at}x': point['x'], f'{at}y': point['y']})
        elif point['type'] == 'linear':
            item.update({
                'type': 'pattern_linear',
                f'start_{at}x': point['x'], f'start_{at}y': point['y'],
                'axis': point['axis'], 'spacing': point['spacing'], 'count': point['count'],
            })
        else:
            item.update({
                'type': 'pattern_grid',
                'start_x': point['x'], 'start_y': point['y'],
                'x_spacing': point['x_spacing'], 'y_spacing': point['y_spacing'],
                'x_count': point['x_count'], 'y_count': point['y_count'],
            })
        if kind != 'drill':
            item[_SIZE_FIELDS[kind]] = operation[_SIZE_FIELDS[kind]]
            item.update(OperationService._cut_settings_to_engine(operation))
        return item

    @staticmethod
    def _rounded_path(operation: Dict) -> RoundedPath:
        """
        A path's points for the engine, with the centre of each arc given by
        a radius, and each rounded corner, worked out. An arc whose radius
        can't reach between its ends is reported and passed on as a straight move.
        """
        points = []
        arc_problems = []
        for index, point in enumerate(operation['points']):
            engine_point = {'x': point['x'], 'y': point['y'], 'line_type': 'straight'}
            if index == 0:
                engine_point['line_type'] = 'start'
            elif point['type'] == 'arc':
                center = (point.get('center_x'), point.get('center_y'))
                if point.get('radius') is not None:
                    previous = operation['points'][index - 1]
                    try:
                        center = arc_center_from_radius(
                            (previous['x'], previous['y']), (point['x'], point['y']),
                            point['radius'], point['direction'], point.get('long_way', False))
                    except ValueError as error:
                        center = None
                        arc_problems.append((index, f"Point {index + 1}: the arc can't be drawn: {error}"))
                if center:
                    engine_point.update({
                        'line_type': 'arc', 'arc_center_x': center[0], 'arc_center_y': center[1]})
                    if point.get('direction'):
                        engine_point['arc_direction'] = point['direction']
            if point['type'] == 'straight' and point.get(RADIUS_KEY):
                engine_point[RADIUS_KEY] = point[RADIUS_KEY]
            points.append(engine_point)
        rounded = round_corners(points)
        return rounded._replace(problems=sorted(arc_problems + rounded.problems))

    @staticmethod
    def path_point_ids(operation: Dict) -> List[Optional[str]]:
        """
        For each point of a path as the engine takes it, the id of the point
        it comes from. A rounded corner is two engine points with one id.
        """
        return [operation['points'][source].get('id')
                for source in OperationService._rounded_path(operation).sources]

    @staticmethod
    def path_problems(operation: Dict) -> List[Tuple[Optional[str], str]]:
        """(point id, message) for each arc of a path that can't be drawn, and
        each corner that can't be rounded, as asked."""
        return [(operation['points'][index].get('id'), message)
                for index, message in OperationService._rounded_path(operation).problems]

    @staticmethod
    def tight_corners(operation: Dict, tool_diameter: float) -> List[int]:
        """
        The rounded corners of a path that a tool of this size can't cut as
        round as asked, and so cuts as a sharp turn that leaves its own radius.

        Returns:
            The position in the path's points of each such corner (0 is the first point)
        """
        rounded = OperationService._rounded_path(operation)
        return [rounded.sources[index] for index in find_tight_corners(
            rounded.points, tool_diameter, operation.get('compensation', 'none'))]

    @staticmethod
    def _line_to_engine(operation: Dict) -> Dict:
        """One path (or a row of copies of it) for the engine."""
        points = OperationService._rounded_path(operation).points

        item = {'id': operation['id'], 'points': points}
        item.update(OperationService._cut_settings_to_engine(operation))
        pattern = operation.get('pattern')
        if pattern:
            item.update({
                'type': 'pattern_linear',
                'axis': pattern['axis'], 'spacing': pattern['spacing'], 'count': pattern['count'],
            })
        return item

    @staticmethod
    def _cut_settings_to_engine(operation: Dict) -> Dict:
        """The settings every circle, hexagon and path carries in the engine's shape."""
        settings = {
            'compensation': operation['compensation'],
            'hold_time': operation.get('hold_time', 0),
        }
        if operation.get('depth'):
            settings['depth'] = operation['depth']
        lead_in = operation.get('lead_in')
        if lead_in:
            settings.update({
                'lead_in_mode': 'manual',
                'lead_in_type': lead_in['type'],
                'lead_in_approach_angle': lead_in['approach_angle'],
            })
        else:
            settings['lead_in_mode'] = 'auto'
        return settings

    @staticmethod
    def from_engine(engine: Dict[str, List[Dict]]) -> List[Dict]:
        """
        Build an operations list from the engine's four lists.

        Neighbouring holes, circles and hexagons that share all their settings
        become one operation with several points; each path is one operation.
        Ids are not carried over: ``normalize`` gives the result new ones.
        """
        operations = []
        for kind, list_name in _ENGINE_LISTS.items():
            for item in (engine or {}).get(list_name) or []:
                if kind == 'line':
                    operations.append(OperationService._line_from_engine(item))
                    continue
                operation = {'type': kind, 'label': '', 'points': []}
                if kind != 'drill':
                    operation[_SIZE_FIELDS[kind]] = item[_SIZE_FIELDS[kind]]
                    operation.update(OperationService._cut_settings_from_engine(item, kind))
                previous = operations[-1] if operations else None
                if previous and {**previous, 'points': []} == operation:
                    operation = previous
                else:
                    operations.append(operation)
                operation['points'].append(OperationService._point_from_engine(item, kind))
        return operations

    @staticmethod
    def _point_from_engine(item: Dict, kind: str) -> Dict:
        at = '' if kind == 'drill' else 'center_'
        item_type = item.get('type', 'single')
        if item_type == 'pattern_linear':
            return {
                'type': 'linear',
                'x': item[f'start_{at}x'], 'y': item[f'start_{at}y'],
                'axis': OperationService._axis_from_engine(item['axis']),
                'spacing': item['spacing'], 'count': item['count'],
            }
        if item_type == 'pattern_grid':
            point = {'type': 'grid', 'x_count': item['x_count'], 'y_count': item['y_count']}
            for axis in ('x', 'y'):
                start, spacing = item[f'start_{axis}'], item[f'{axis}_spacing']
                if spacing < 0:
                    # Old grids could run towards -X or -Y. A grid now always grows
                    # in +X and +Y: the same places, starting from the far corner.
                    start += spacing * (item[f'{axis}_count'] - 1)
                    spacing = -spacing
                point[axis], point[f'{axis}_spacing'] = start, spacing
            return point
        return {'type': 'single', 'x': item[f'{at}x'], 'y': item[f'{at}y']}

    @staticmethod
    def _line_from_engine(item: Dict) -> Dict:
        points = []
        for index, engine_point in enumerate(item.get('points') or []):
            point = {'type': 'straight', 'x': engine_point['x'], 'y': engine_point['y']}
            if index > 0 and engine_point.get('line_type') == 'arc':
                point.update({
                    'type': 'arc',
                    # The engine treats a missing centre as the end point
                    'center_x': engine_point.get('arc_center_x', engine_point['x']),
                    'center_y': engine_point.get('arc_center_y', engine_point['y']),
                    'direction': (engine_point.get('arc_direction') or '').lower() or None,
                })
            points.append(point)

        operation = {'type': 'line', 'label': '', 'points': points, 'pattern': None}
        operation.update(OperationService._cut_settings_from_engine(item, 'line'))
        if item.get('type') == 'pattern_linear':
            operation['pattern'] = {
                'axis': OperationService._axis_from_engine(item['axis']),
                'spacing': item['spacing'], 'count': item['count'],
            }
        return operation

    @staticmethod
    def _cut_settings_from_engine(item: Dict, kind: str) -> Dict:
        lead_in = None
        if item.get('lead_in_mode') == 'manual':
            lead_in_type = item.get('lead_in_type', _DEFAULT_LEAD_IN_TYPE[kind])
            lead_in_type = _OLD_LEAD_IN_TYPES.get(lead_in_type, lead_in_type)
            if lead_in_type not in _LEAD_IN_TYPES:
                lead_in_type = 'none'  # What the engine does with a type it can't use
            lead_in = {
                'type': lead_in_type,
                'approach_angle': item.get('lead_in_approach_angle', 90),
            }
        return {
            'compensation': item.get('compensation', _DEFAULT_COMPENSATION[kind]),
            'hold_time': item.get('hold_time', 0),
            'depth': item.get('depth'),
            'lead_in': lead_in,
        }

    @staticmethod
    def _axis_from_engine(axis: str) -> str:
        """The engine also accepts a bare 'x' or 'y', meaning the positive direction."""
        axis = axis.lower().strip()
        return axis if axis[-1] in '+-' else f'{axis}+'
