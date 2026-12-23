"""Turning an Onshape part into a GPRO part: read its shape, plan its jobs, create it.

ROUGH TEST (plans/onshape-import.md). Parts come from the saved library
(web/services/onshape_library.py). Reading a part costs one Onshape call the
first time.
"""
import math
from typing import Dict, List, Optional, Tuple

from src.onshape_geometry import (
    TOLERANCE, as_circle, as_hexagon, flat_faces, outside_faces, part_size, read_face, svg_path,
    unsupported_edges)
from src.pattern_expander import find_patterns
from web.services.errors import InvalidError, NotFoundError
from web.services.gcode_service import GCodeService
from web.services.job_service import JobService
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService

STOCK_BORDER = 0.5       # inches of stock left and below, so an outside cut stays above zero
MILL_FIT = 0.8           # an end mill is at most this much of the hole it cuts: any
                         # more and it plunges rather than cutting its way down
DRILLED_UP_TO = 0.27     # inches: a round hole through the part up to this size is drilled
DRILL_OVER = 0.01        # inches: how much bigger than the hole its drill may be...
DRILL_UNDER = 0.003      # ...and how much smaller, so a bolt still fits
MOST_FACES = 6           # drawn on a part's page
THICKNESS_MATCH = 0.01   # inches: a sheet this close to the part's thickness fits it


def _size_in(tool) -> float:
    return tool.size / 25.4 if tool.size_unit == 'mm' else tool.size


def _r(value) -> float:
    return round(float(value), 4)


class OnshapeService:

    # --- Reading one part ---

    @staticmethod
    def _body(entry: Dict) -> Dict:
        data = OnshapeClient.body_details(
            entry['document_id'], 'w', entry['workspace_id'], entry['element_id'])
        body = next((body for body in data['bodies'] if body['id'] == entry['part_id']), None)
        if not body:
            raise NotFoundError('That part in its Onshape Part Studio')
        return body

    @staticmethod
    def _faces(body: Dict) -> List[Dict]:
        """The flat faces to show: the largest, and the others with something in them. Two
        opposite faces that match are given once."""
        outside = outside_faces(body)
        drills = [tool for tool in SettingsService.get_all_tools() if tool.tool_type == 'drill']
        shown = []
        for face in outside[:1] + [face for face in outside[1:] if not all(
                loop.get('isOuter') for loop in face['loops'])]:
            read = read_face(body, face)
            found = {
                'width': _r(read['size'][0]), 'height': _r(read['size'][1]),
                'features': OnshapeService._features(read, drills), 'both_sides': False,
                'drawing': ' '.join(svg_path(loop['path'], read['size'][1])
                                    for loop in read['loops']),
            }
            normal = read['flat'].normal
            twin = next((other for opposite, other in shown if normal @ opposite < -0.999 and all(
                found[key] == other[key] for key in ('width', 'height', 'features'))), None)
            if twin:
                twin['both_sides'] = True
            elif len(shown) < MOST_FACES:
                shown.append((normal, found))
        return [found for _, found in shown]

    @staticmethod
    def _features(face: Dict, drills: List) -> List[Dict]:
        """What is cut into a face: each size of hole and hexagon, and other cutouts, counted."""
        counts = {}
        for loop in face['loops']:
            if loop['outer']:
                continue
            circle, hexagon = as_circle(loop['path']), as_hexagon(loop['path'])
            kind, size = (('hole', _r(circle[1])) if circle
                          else ('hexagon', _r(hexagon[1])) if hexagon else ('cutout', None))
            through = loop['depth'] >= face['thickness'] - TOLERANCE
            key = kind, size, None if through else _r(loop['depth'])
            counts[key] = counts.get(key, 0) + 1
        found = []
        for (kind, size, depth), count in sorted(
                counts.items(), key=lambda item: (item[0][0] != 'hole', item[0][0], item[0][1] or 0,
                                                  item[0][2] or 0)):
            drill = (OnshapeService._drill_for(size, drills)
                     if kind == 'hole' and size <= DRILLED_UP_TO else None)
            found.append({'kind': kind, 'size': size, 'depth': depth, 'count': count,
                          'drill': drill.description if drill else None})
        return found

    @staticmethod
    def read(part_id: str, material_id: Optional[str] = None, mentor: bool = False) -> Dict:
        """What GPRO would make of a part, before anything is created."""
        entry = OnshapeLibrary.part(part_id, mentor)
        body = OnshapeService._body(entry)
        about = {
            'part': entry, 'size': [_r(side) for side in part_size(body)],
            'modified_at': OnshapeLibrary.place(entry['document_id'], mentor)['modified_at'],
            'faces': OnshapeService._faces(body)}
        flat = flat_faces(body)
        if not flat:
            return {**about, 'materials': [], 'material_id': None, 'can_create': False, 'jobs': [],
                    'notes': ['This part has no flat face, so GPRO cannot cut it.']}
        face = read_face(body, flat[0])
        sheets = [material for material in SettingsService.get_all_materials()
                  if material.form == 'sheet' and material.thickness
                  and abs(material.thickness - face['thickness']) <= THICKNESS_MATCH]
        material = next((sheet for sheet in sheets if sheet.id == material_id), None) \
            or next(iter(sheets), None)
        jobs, notes = OnshapeService._plan(face, material)
        if not sheets:
            notes.insert(0, f'No sheet in GPRO is {face["thickness"]:.3f}" thick. This may not be '
                            'a flat plate, or its stock needs adding under Settings > Materials.')
        return {
            **about, 'materials': sheets,
            'material_id': material.id if material else None,
            'can_create': bool(material and jobs), 'jobs': jobs, 'notes': notes,
        }

    @staticmethod
    def create_part(part_id: str, name: str, category: str, material_id: str,
                    mentor: bool = False, linked_by: Optional[str] = None):
        """Make the GPRO part, with its jobs, linked to the Onshape part it came from."""
        plan = OnshapeService.read(part_id, material_id, mentor)
        if not plan['can_create'] or plan['material_id'] != material_id:
            raise InvalidError("That material doesn't fit this part.")
        part = PartService.create(
            {'name': name, 'category': category, 'material_id': material_id})
        try:
            for job in plan['jobs']:
                created = JobService.create(part.id, {
                    key: job[key] for key in ('name', 'job_type', 'tool_id')})
                JobService.update(created.id, {'operations': job['operations']})
            OnshapeLinkService.link_import(part.id, plan['part'], linked_by)
        except Exception:
            PartService.delete(part.id)   # not half a part
            raise
        return PartService.get(part.id)

    # --- Shapes to jobs ---

    @staticmethod
    def _plan(face: Dict, material) -> Tuple[List[Dict], List[str]]:
        """Jobs in run order (drills, then one cut job, outside last), and
        what a person should know."""
        tools = [tool for tool in SettingsService.get_all_tools()
                 if material and GCodeService.get_gcode_params(material, tool.size, tool.tool_type)]
        drills = [tool for tool in SettingsService.get_all_tools() if tool.tool_type == 'drill']
        thickness, notes = face['thickness'], []
        drilled, circles, hexagons, inner, outer = {}, {}, {}, [], []
        narrowest = []   # the widest tool each milled inside shape allows

        for loop in face['loops']:
            path = loop['path']
            part_way = loop['depth'] < thickness - TOLERANCE
            depth = _r(loop['depth']) if part_way else None
            if part_way and loop['depth'] < TOLERANCE:
                notes.append('A shape has no walls GPRO can read, so it was left out.')
                continue
            odd = unsupported_edges(path)
            if odd or 'DOES NOT CLOSE' in loop['joined']:
                notes.append(f'{"The outside" if loop["outer"] else "An inside shape"} has a curve '
                             "GPRO can't cut yet, so it was LEFT OUT.")
                continue
            if set(loop['walls']) & {'CONE', 'TORUS'}:
                notes.append('An edge has a countersink, chamfer or fillet. Check its depth.')
            circle, hexagon = as_circle(path), as_hexagon(path)
            if circle and not loop['outer']:
                (x, y), diameter = circle
                if not part_way and diameter <= DRILLED_UP_TO:
                    drilled.setdefault(_r(diameter), []).append((x, y))
                    continue
                circles.setdefault((_r(diameter), depth), []).append((x, y))
                narrowest.append(diameter * MILL_FIT)
            elif hexagon and hexagon[2] and not loop['outer']:
                (x, y), size, _ = hexagon
                hexagons.setdefault((_r(size), depth), []).append((x, y))
                narrowest.append(size * MILL_FIT)
            else:
                (outer if loop['outer'] else inner).append((path, depth))
                # Arcs the tool runs along the inside of: it has to fit into them
                way = OnshapeService._way(path)
                narrowest += [2 * edge['radius'] for edge in path if 'center' in edge
                              and (edge['direction'] == way) != loop['outer']]
                if not loop['outer']:
                    width = min(max(edge[at][axis] for edge in path for at in ('start', 'end'))
                                - min(edge[at][axis] for edge in path for at in ('start', 'end'))
                                for axis in (0, 1))
                    narrowest.append(width * MILL_FIT)

        def points(places):
            return [{'type': 'single', 'x': _r(x + STOCK_BORDER), 'y': _r(y + STOCK_BORDER)}
                    for x, y in places]

        jobs = []
        by_drill = {}   # one job per drill; a size with no drill gets its own
        for diameter, places in sorted(drilled.items()):
            drill = OnshapeService._drill_for(diameter, drills)
            job = by_drill.setdefault(drill.id if drill else diameter, OnshapeService._job(
                f'Drill {_size_in(drill):g}"' if drill else f'Drill {diameter:g}" (choose a drill)',
                'drill', drill, []))
            job['operations'].append({
                'type': 'drill', 'label': f'{diameter:g}" holes',
                'points': find_patterns([(float(x) + STOCK_BORDER, float(y) + STOCK_BORDER)
                                         for x, y in places])})
            if not drill:
                notes.append(f'No drill in GPRO suits the {diameter:g}" holes. Choose one on the '
                             'part screen, or add the right size under Settings > Tools.')
            elif drill not in tools:
                notes.append(f'The {_size_in(drill):g}" drill has no settings for this material. '
                             'Add them under Settings > Materials before making G-code.')
        jobs += by_drill.values()

        operations = [
            {'type': 'circle', 'label': f'{diameter:g}" holes', 'diameter': diameter,
             'compensation': 'interior', 'depth': depth, 'points': points(places)}
            for (diameter, depth), places in sorted(circles.items(), key=lambda item: item[0][0])
        ] + [
            {'type': 'hexagon', 'label': f'{size:g}" hexagons', 'flat_to_flat': size,
             'compensation': 'interior', 'depth': depth, 'points': points(places)}
            for (size, depth), places in hexagons.items()
        ] + [
            {'type': 'line', 'label': label, 'compensation': side, 'depth': depth,
             'points': OnshapeService._path(path)}
            for label, side, paths in (('Cutout', 'interior', inner), ('Outside', 'exterior', outer))
            for path, depth in paths
        ]
        if operations:
            mills = sorted((tool for tool in tools if tool.tool_type != 'drill'), key=_size_in)
            fitting = [mill for mill in mills if _size_in(mill) <= min(narrowest, default=99) + 0.0001]
            mill = fitting[-1] if fitting else next(iter(mills), None)
            if mills and not fitting:
                notes.append('No end mill fits the tightest inside shape with room to move. '
                             'The smallest was chosen: check those cuts.')
            if material and not mill:
                notes.append('No end mill has cutting settings for this material.')
            if mill and any(op.get('depth') and (op.get('diameter') or op.get('flat_to_flat') or 99)
                            > 2 * _size_in(mill) for op in operations):
                notes.append("A pocket is wider than the tool can clear: GPRO cuts its outline, "
                             'and the middle stays.')
            if mill:
                jobs.append(OnshapeService._job(f'Cut {_size_in(mill):g}"', 'cut', mill, operations))
            else:
                jobs = []   # never offer a part with its cuts missing
        return jobs, list(dict.fromkeys(notes))

    @staticmethod
    def _job(name: str, job_type: str, tool, operations: List[Dict]) -> Dict:
        return {'name': name[:200], 'job_type': job_type, 'tool_id': tool.id if tool else None,
                'tool': tool.description if tool else None, 'operations': operations}

    @staticmethod
    def _drill_for(diameter: float, drills: List):
        """The closest drill that suits a hole, or None. Sizes are compared
        with a little slack, as 0.159 - 0.156 is not quite 0.003 to a computer."""
        suits = [drill for drill in drills
                 if -DRILL_UNDER - 1e-6 <= _size_in(drill) - diameter <= DRILL_OVER + 1e-6]
        return min(suits, key=lambda drill: abs(_size_in(drill) - diameter), default=None)

    @staticmethod
    def _way(path) -> str:
        """The way a loop runs round. An arc turning the same way bulges out of
        the shape; one turning the other way bulges into it."""
        area = 0
        for edge in path:
            area += edge['start'][0] * edge['end'][1] - edge['end'][0] * edge['start'][1]
            if 'center' in edge:   # and what the arc adds beyond a straight line
                bulge = edge['radius'] ** 2 * (edge['sweep'] - math.sin(edge['sweep']))
                area += bulge if edge['direction'] == 'ccw' else -bulge
        return 'ccw' if area > 0 else 'cw'

    @staticmethod
    def _path(path) -> List[Dict]:
        """A closed loop as a line operation's points."""
        def at(point):
            return {'x': _r(point[0] + STOCK_BORDER), 'y': _r(point[1] + STOCK_BORDER)}
        points = [{'type': 'straight', **at(path[0]['start'])}]
        for edge in path:
            if 'center' in edge:
                # Rounding must not leave a half circle's radius too short to reach
                end, last = at(edge['end']), points[-1]
                reach = math.hypot(end['x'] - last['x'], end['y'] - last['y']) / 2
                radius = max(_r(edge['radius']), math.ceil(reach * 1e5) / 1e5)
                points.append({'type': 'arc', **end, 'radius': radius,
                               'direction': edge['direction'],
                               'long_way': bool(edge['sweep'] > 3.1416)})
            else:
                points.append({'type': 'straight', **at(edge['end'])})
        points[-1].update(at(path[0]['start']))   # end exactly where it began
        return points
