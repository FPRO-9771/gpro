"""Turning an Onshape part into a GPRO part: read its shape, plan its jobs, create it.

ROUGH TEST (plans/onshape-import.md). Parts come from the saved library
(web/services/onshape_library.py). Reading a part costs one Onshape call the
first time.
"""
import math
from typing import Dict, List, Optional, Tuple

import numpy as np

from src.onshape_geometry import (
    TOLERANCE, as_circle, as_hexagon, flat_faces, outside_faces, part_size, read_face, side_face,
    svg_path, tube_shape, unsupported_edges)
from src.pattern_expander import expand_all_operations, find_patterns
from web.services.errors import InvalidError, NotFoundError
from web.services.gcode_service import GCodeService
from web.services.job_service import JobService
from web.services.operation_service import OperationService
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_usage import OnshapeUsage
from web.services.part_service import PartService
from web.services.settings_service import SettingsService
from web.services.tube_service import NONE, SAME, CUTS, SIDES, TubeService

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
        OnshapeUsage.about(f'{entry["document"]}: {entry["title"]}')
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
        about['tube'] = None
        tube = tube_shape(body)
        if tube:
            return {**about, **OnshapeService._tube_plan(body, tube, material_id)}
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
    def create_part(part_id: str, name: str, project_id: int, category: str, material_id: str,
                    mentor: bool = False, linked_by: Optional[str] = None,
                    cut_to_length: bool = True):
        """
        Make the GPRO part, with its jobs, linked to the Onshape part it came from.

        Args:
            cut_to_length: For a tube: add a cut across every side at the
                part's length, for stock that is longer than the part. Not
                wanted if the stock is already cut to length
        """
        plan = OnshapeService.read(part_id, material_id, mentor)
        if not plan['can_create'] or plan['material_id'] != material_id:
            raise InvalidError("That material doesn't fit this part.")
        tube = plan['tube']
        part = PartService.create({
            'name': name, 'project_id': project_id, 'category': category, 'material_id': material_id,
            'working_length': tube['length'] if tube else None})
        try:
            for job in plan['jobs']:
                created = JobService.create(part.id, {
                    key: job[key] for key in ('name', 'job_type', 'tool_id', 'tube_side')})
                JobService.update(created.id, {'operations': job['operations']})
            for side in tube['sides'] if tube else []:
                if side['answer'] in (NONE, SAME):
                    TubeService.set_side(part.id, side['side'], side['answer'])
            if tube and cut_to_length:
                # The end on the stop is the part's own; the other is cut here
                TubeService.cut_off(part.id, tube['length'], 'start', tube['cut_off_tool_id'])
            OnshapeLinkService.link_import(part.id, plan['part'], linked_by)
        except Exception:
            PartService.delete(part.id, keep=False)   # not half a part
            raise
        return PartService.get(part.id)

    # --- Shapes to jobs ---

    @staticmethod
    def _plan(face: Dict, material, border: float = STOCK_BORDER,
              outline: bool = True) -> Tuple[List[Dict], List[str]]:
        """Jobs in run order (drills, then one cut job, outside last), and
        what a person should know.

        Args:
            border: Stock left of and below the face's outline, in inches
            outline: Cut round the outside of the face. Not for a side of a
                tube, whose outline is the stock's own edge
        """
        tools = [tool for tool in SettingsService.get_all_tools()
                 if material and GCodeService.get_gcode_params(material, tool.size, tool.tool_type)]
        drills = [tool for tool in SettingsService.get_all_tools() if tool.tool_type == 'drill']
        thickness, notes = face['thickness'], []
        drilled, circles, hexagons, inner, outer = {}, {}, {}, [], []
        narrowest = []   # the widest tool each milled inside shape allows

        for loop in face['loops']:
            if loop['outer'] and not outline:
                continue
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
            return [{'type': 'single', 'x': _r(x + border), 'y': _r(y + border)}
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
                'points': find_patterns([(float(x) + border, float(y) + border)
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
             'points': OnshapeService._path(path, border)}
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

    # --- Tubes: a side at a time (plans/tubes.md) ---

    @staticmethod
    def _tube_plan(body: Dict, tube: Dict, material_id: Optional[str]) -> Dict:
        """
        What ``read`` says of a tube: the tube materials that fit, its jobs side
        by side, and what each side is.

        X runs along the tube and each side is read with its Y = 0 on the edge
        it shares with the next (web/services/tube_service.py). Side 1 is the
        wide side with the most cut into it. An opposite side that matches,
        mirrored, comes in as the same and has no jobs of its own.
        """
        wall, length = tube['wall'], tube['length']
        section = sorted(tube['size'], reverse=True)
        tubes = [material for material in SettingsService.get_all_materials()
                 if material.form == 'tube' and material.wall_thickness
                 and abs(material.wall_thickness - wall) <= THICKNESS_MATCH
                 and all(abs(a - b) <= THICKNESS_MATCH for a, b in zip(
                     sorted((material.outer_width, material.outer_height), reverse=True), section))]
        material = next((found for found in tubes if found.id == material_id), None) \
            or next(iter(tubes), None)
        notes = []
        if not tubes:
            notes.append(f'This is a {section[0]:g} x {section[1]:g}" tube with a {wall:g}" wall. '
                         'GPRO has no tube that size: add it under Settings > Materials.')
        width, height = (material.outer_width, material.outer_height) if material else section

        # Sides 1 and 3 are ``width`` across, so they face the way the tube is ``height`` thick
        thin = 0 if abs(tube['size'][0] - height) <= THICKNESS_MATCH else 1
        facing = tube['across'][thin]
        cut_into = {sign: len((side_face(body, sign * facing) or {}).get('loops', []))
                    for sign in (1, -1)}
        first = facing if cut_into[1] >= cut_into[-1] else -facing
        along = tube['axis']
        normals = [first, np.cross(along, first), -first, -np.cross(along, first)]

        jobs, sides = {}, []
        for side, normal in zip(SIDES, normals):
            across = width if side in (1, 3) else height
            face = side_face(body, normal)
            jobs[side] = []
            if face:
                read = read_face(body, face, along)
                read['thickness'] = wall   # A side is cut one wall deep
                jobs[side], side_notes = OnshapeService._plan(read, material, border=0, outline=False)
                notes += side_notes
                outer = next((loop for loop in read['loops'] if loop['outer']), None)
                square = outer and len(outer['path']) == 4 and all(
                    abs(got - want) <= THICKNESS_MATCH
                    for got, want in zip(read['size'], (length, across)))
                if not square:
                    notes.append(f"Side {side} is not a plain rectangle. Cuts on the ends of a "
                                 "tube are not read: check where this side's cuts are.")
            for job in jobs[side]:
                job['tube_side'] = side
            sides.append({'side': side, 'width': _r(across), 'answer': CUTS if jobs[side] else NONE})

        # An opposite side that is the first one mirrored needs no jobs of its own
        for entry in sides[2:]:
            other = sides[entry['side'] - 3]
            mirrored = [{**job, 'operations': OperationService.mirror(job['operations'], other['width'])}
                        for job in jobs[other['side']]]
            if mirrored and OnshapeService._cuts(mirrored) == OnshapeService._cuts(jobs[entry['side']]):
                entry['answer'], jobs[entry['side']] = SAME, []

        planned = [job for side in SIDES for job in jobs[side]]
        # What cuts the tube to length: the end mill already in use, or else the biggest there is
        mills = sorted((tool for tool in SettingsService.get_all_tools() if tool.tool_type != 'drill'
                        and material and GCodeService.get_gcode_params(material, tool.size, tool.tool_type)),
                       key=_size_in)
        in_use = next((job['tool_id'] for job in planned if job['job_type'] == 'cut'), None)
        cut_off = next((mill for mill in mills if mill.id == in_use), mills[-1] if mills else None)
        return {
            'materials': tubes, 'material_id': material.id if material else None,
            # A tube with nothing cut into it can still be cut to length
            'can_create': bool(material and (planned or cut_off)), 'jobs': planned,
            'notes': list(dict.fromkeys(notes)),
            'tube': {'length': _r(length), 'width': _r(width), 'height': _r(height),
                     'wall': _r(wall), 'sides': sides,
                     'cut_off_tool_id': cut_off.id if cut_off else None,
                     'cut_off_tool': cut_off.description if cut_off else None},
        }

    @staticmethod
    def _cuts(jobs: List[Dict]) -> List:
        """Everything a list of planned jobs cuts, in an order that doesn't depend
        on how it was written down: for telling whether two sides are alike."""
        found = []
        for job in jobs:
            # Planned operations have no ids yet, and the engine wants them
            expanded = expand_all_operations(OperationService.to_engine(
                OperationService.normalize(job['operations'], job['job_type'])))
            found += [(job['tool_id'], 'drill', round(x, 3), round(y, 3))
                      for x, y in expanded['drill_points']]
            for kind, size in (('circular_cuts', 'diameter'), ('hexagonal_cuts', 'flat_to_flat')):
                found += [(job['tool_id'], kind, cut[size], cut.get('depth'),
                           round(cut['center_x'], 3), round(cut['center_y'], 3))
                          for cut in expanded[kind]]
            # A closed path names the point it starts at twice, wherever that is
            found += [(job['tool_id'], 'line', cut.get('depth'), tuple(sorted(
                {(round(point['x'], 3), round(point['y'], 3)) for point in cut['points']})))
                for cut in expanded['line_cuts']]
        return sorted(found, key=repr)

    @staticmethod
    def _job(name: str, job_type: str, tool, operations: List[Dict]) -> Dict:
        return {'name': name[:200], 'job_type': job_type, 'tool_id': tool.id if tool else None,
                'tool': tool.description if tool else None, 'operations': operations,
                'tube_side': None}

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
    def _path(path, border: float = STOCK_BORDER) -> List[Dict]:
        """A closed loop as a line operation's points."""
        def at(point):
            return {'x': _r(point[0] + border), 'y': _r(point[1] + border)}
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
