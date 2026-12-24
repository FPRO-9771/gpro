"""Onshape geometry: one flat face of a part, as loops of lines and arcs in inches.

Reads the bodies in a Part Studio's ``bodydetails`` response. Nothing here
calls Onshape or knows about GPRO's tools. Used by the Onshape library
(web/services/onshape_service.py) and scripts/onshape_probe.py.
"""
import math

import numpy as np

INCHES_PER_METER = 1 / 0.0254   # Onshape gives every length in metres
TOLERANCE = 0.0005              # inches: closer than this is the same point


def inches(vector):
    return np.array([vector['x'], vector['y'], vector['z']], dtype=float) * INCHES_PER_METER


def unit(vector):
    array = np.array([vector['x'], vector['y'], vector['z']], dtype=float)
    return array / np.linalg.norm(array)


def edge_points(edge):
    geometry = edge.get('geometry') or {}
    return [inches(geometry[key]) for key in ('startPoint', 'quarterPoint', 'midPoint', 'endPoint')
            if geometry.get(key)]


def face_points(face, edges):
    return [point for loop in face.get('loops', []) for coedge in loop['coedges']
            for point in edge_points(edges[coedge['edgeId']])]


class Flat:
    """A flat face looked at from outside the part: 3D points to X, Y and depth."""

    def __init__(self, face, points, along=None):
        """``along`` is the direction X runs, if it matters; it has to lie in the face."""
        self.origin = inches(face['surface']['origin'])
        normal = unit(face['surface']['normal'])
        # Point the normal away from the rest of the part, whichever way Onshape gave it.
        if np.mean([np.dot(point - self.origin, normal) for point in points]) > 0:
            normal = -normal
        self.normal = normal
        if along is None:
            # Keep Onshape's X as X where the face allows it.
            along = np.array([1.0, 0, 0]) if abs(normal[0]) < 0.9 else np.array([0, 1.0, 0])
        self.u = along - np.dot(along, normal) * normal
        self.u /= np.linalg.norm(self.u)
        self.v = np.cross(normal, self.u)
        self.shift = np.zeros(2)

    def xy(self, point):
        offset = point - self.origin
        return np.array([np.dot(offset, self.u), np.dot(offset, self.v)]) - self.shift

    def depth(self, point):
        return -float(np.dot(point - self.origin, self.normal))


def flat_edge(edge, forward, flat):
    """One edge in X, Y in the direction the loop travels."""
    points = [flat.xy(point) for point in edge_points(edge)]
    curve = edge.get('curve') or {}
    if len(points) < 2:
        return {'type': 'NO GEOMETRY', 'start': np.zeros(2), 'end': np.zeros(2), 'points': []}
    start, end = (points[0], points[-1]) if forward else (points[-1], points[0])
    result = {'type': curve.get('type', 'UNKNOWN'), 'start': start, 'end': end, 'points': points}
    if result['type'] == 'CIRCLE' and len(points) == 4:
        center = flat.xy(inches(curve['origin']))
        angle = {key: math.atan2(*(point - center)[::-1])
                 for key, point in (('start', start), ('mid', points[2]), ('end', end))}
        turn = (angle['end'] - angle['start']) % math.tau
        closed = np.linalg.norm(end - start) < TOLERANCE
        if closed:
            sweep, ccw = math.tau, True
        else:
            # Counterclockwise if the middle of the arc comes before its end that way round.
            ccw = (angle['mid'] - angle['start']) % math.tau < turn
            sweep = turn if ccw else math.tau - turn
        result.update(center=center, radius=curve['radius'] * INCHES_PER_METER, sweep=sweep,
                      direction='ccw' if ccw else 'cw')
        first = angle['start'] if ccw else angle['end']
        for quarter in range(4):   # the arc's furthest points left, right, up and down
            at = quarter * math.pi / 2
            if (at - first) % math.tau <= sweep:
                points.append(center + result['radius'] * np.array([math.cos(at), math.sin(at)]))
    return result


def flat_loop(loop, edges, flat):
    """A loop's edges end to start, and how they had to be joined."""
    coedges = loop['coedges']
    path = [flat_edge(edges[c['edgeId']], c.get('orientation', True), flat) for c in coedges]

    def gap(path):
        return max(np.linalg.norm(a['end'] - b['start'])
                   for a, b in zip(path, path[1:] + path[:1]))

    if gap(path) < TOLERANCE:
        return path, "in order, using Onshape's direction flags"

    # Otherwise join them by where they touch.
    left = list(coedges)
    path = [flat_edge(edges[left[0]['edgeId']], True, flat)]
    left.pop(0)
    while left:
        options = [(np.linalg.norm(path[-1]['end'] - candidate['start']), index, candidate)
                   for index, coedge in enumerate(left)
                   for candidate in (flat_edge(edges[coedge['edgeId']], way, flat)
                                     for way in (True, False))]
        _, index, best = min(options, key=lambda option: option[0])
        path.append(best)
        left.pop(index)
    size = gap(path)
    return path, ('joined by position; the direction flags did not work' if size < TOLERANCE
                  else f'DOES NOT CLOSE: gap of {size:.4f}"')


def flat_faces(body):
    """The part's flat faces, largest first."""
    return sorted((face for face in body['faces'] if face['surface'].get('type') == 'PLANE'),
                  key=lambda face: -face.get('area', 0))


def outside_faces(body):
    """The flat faces with nothing of the part in front of them, largest first."""
    points = np.array([point for edge in body['edges'] for point in edge_points(edge)])
    found = []
    for face in flat_faces(body):
        origin, normal = inches(face['surface']['origin']), unit(face['surface']['normal'])
        ahead = (points - origin) @ normal
        if ahead.max() < TOLERANCE or ahead.min() > -TOLERANCE:
            found.append(face)
    return found


def part_size(body):
    """The sides of the box the part fits in, longest first."""
    corners = [inches(face['box'][corner]) for face in body['faces'] if face.get('box')
               for corner in ('minCorner', 'maxCorner')]
    points = corners or [point for edge in body['edges'] for point in edge_points(edge)]
    return sorted(np.ptp(np.array(points), axis=0).tolist(), reverse=True)


def tube_shape(body):
    """
    What makes a part a straight rectangular tube, or None if it isn't one.

    A tube has four flat outside faces round a hollow, and its walls are the
    same thickness all round. It can lie at any angle in its Part Studio.

    Returns a dict: 'axis' (the direction it runs), 'across' (the two
    directions square to that, each the normal of a pair of sides), 'size'
    (how far it reaches in each of those), 'wall' and 'length', in inches.
    """
    outside = outside_faces(body)
    if len(outside) < 4:
        return None
    points = np.array([point for edge in body['edges'] for point in edge_points(edge)])
    first = unit(outside[0]['surface']['normal'])
    second = next((normal for normal in (unit(face['surface']['normal']) for face in outside[1:])
                   if abs(normal @ first) < 1e-3), None)
    if second is None:
        return None
    axis = np.cross(first, second)
    reach = {key: (float((points @ direction).min()), float((points @ direction).max()))
             for key, direction in (('first', first), ('second', second), ('axis', axis))}
    length = reach['axis'][1] - reach['axis'][0]

    walls = []
    for key, direction, other in (('first', first, 'second'), ('second', second, 'first')):
        low, high = reach[key]
        inner = {}   # where each flat face inside the part is, and how much of it there is
        for face in flat_faces(body):
            if abs(abs(unit(face['surface']['normal']) @ direction) - 1) > 1e-4:
                continue
            at = float(inches(face['surface']['origin']) @ direction)
            if low + TOLERANCE < at < high - TOLERANCE:
                inner[round(at, 3)] = inner.get(round(at, 3), 0) + face.get('area', 0) * INCHES_PER_METER ** 2
        # The hollow's two sides are the biggest face in each half: a pocket's floor is small
        middle = (low + high) / 2
        halves = [[at for at in inner if (at < middle) == below] for below in (True, False)]
        if not all(halves):
            return None
        near, far = (max(half, key=inner.get) for half in halves)
        walls += [near - low, high - far]
        # The hollow runs from end to end: its sides are most of the tube's length
        across = reach[other][1] - reach[other][0] - 2 * walls[-1]
        if across <= 0 or min(inner[near], inner[far]) < 0.5 * length * across:
            return None
    if max(walls) - min(walls) > 0.002:
        return None
    return {'axis': axis, 'across': (first, second), 'length': length,
            'size': tuple(reach[key][1] - reach[key][0] for key in ('first', 'second')),
            'wall': float(np.mean(walls))}


def side_face(body, outward):
    """The largest flat outside face that looks out along ``outward``, or None."""
    points = np.array([point for edge in body['edges'] for point in edge_points(edge)])
    edge = float((points @ outward).max())
    for face in outside_faces(body):   # largest first
        if abs(abs(unit(face['surface']['normal']) @ outward) - 1) < 1e-4 \
                and abs(float(inches(face['surface']['origin']) @ outward) - edge) < TOLERANCE:
            return face
    return None


def read_face(body, face, along=None):
    """
    A flat face as closed loops, with 0,0 at the bottom left of its outline.

    ``along`` is the direction X runs, for faces that have to be read the
    same way round (the sides of a tube). Left out, it is Onshape's X where
    the face allows.

    Returns a dict: 'flat' (the projection), 'size' (width, height),
    'thickness' (how far the part goes behind the face) and 'loops', each with
    'outer', 'path' (edges end to start), 'joined' (how), 'depth' (how deep its
    walls go) and 'walls' (their surface types).
    """
    edges = {edge['id']: edge for edge in body['edges']}
    points = [point for edge in edges.values() for point in edge_points(edge)]
    flat = Flat(face, points, along)
    outline = np.array([point for loop in face['loops']
                        for edge in flat_loop(loop, edges, flat)[0] for point in edge['points']])
    flat.shift = outline.min(axis=0)
    walls_at = {}   # each edge's faces
    for other in body['faces']:
        for loop in other.get('loops', []):
            for coedge in loop['coedges']:
                walls_at.setdefault(coedge['edgeId'], {})[id(other)] = other
    loops = []
    for loop in face['loops']:
        path, joined = flat_loop(loop, edges, flat)
        walls = {key: wall for coedge in loop['coedges']
                 for key, wall in walls_at[coedge['edgeId']].items() if wall is not face}.values()
        loops.append({
            'outer': bool(loop.get('isOuter')), 'path': path, 'joined': joined,
            'depth': max((flat.depth(point) for wall in walls
                          for point in face_points(wall, edges)), default=0),
            'walls': sorted({wall['surface'].get('type', '?') for wall in walls}),
        })
    return {'flat': flat, 'size': outline.max(axis=0) - flat.shift, 'loops': loops,
            'thickness': max(flat.depth(point) for point in points)}


def as_circle(path):
    """(centre, diameter) if a loop is one full circle, else None."""
    first = path[0]
    if any('center' not in edge or np.linalg.norm(edge['center'] - first['center']) > TOLERANCE
           or abs(edge['radius'] - first['radius']) > TOLERANCE for edge in path):
        return None
    if abs(sum(edge['sweep'] for edge in path) - math.tau) > 0.001:
        return None
    return first['center'], 2 * first['radius']


def as_hexagon(path):
    """(centre, flat to flat, point-up?) if a loop is a regular hexagon, else None."""
    if len(path) != 6 or {edge['type'] for edge in path} != {'LINE'}:
        return None
    points = [edge['start'] for edge in path]
    center = np.mean(points, axis=0)
    reach = [np.linalg.norm(point - center) for point in points]
    sides = [np.linalg.norm(edge['end'] - edge['start']) for edge in path]
    if max(reach) - min(reach) > 0.002 or max(sides) - min(sides) > 0.002:
        return None
    return (center, math.sqrt(3) * float(np.mean(reach)),
            any(abs(point[0] - center[0]) < 0.002 for point in points))


def unsupported_edges(path):
    """The kinds of edge in a loop that are neither lines nor arcs, e.g. splines."""
    return sorted({edge['type'] for edge in path
                   if edge['type'] != 'LINE' and 'center' not in edge})


def svg_path(path, height):
    """A loop as SVG path data, with Y turned to run down from ``height``. A curve that
    is neither a line nor an arc is drawn through the points Onshape gives."""
    def at(point):
        return f'{point[0]:.4f} {height - point[1]:.4f}'

    parts = [f'M {at(path[0]["start"])}']
    for edge in path:
        if 'center' in edge:
            radius, turn = edge['radius'], 0 if edge['direction'] == 'ccw' else 1
            if edge['sweep'] >= math.tau - 0.001:   # SVG can't draw a whole circle in one
                across = 2 * edge['center'] - edge['start']
                parts += [f'A {radius:.4f} {radius:.4f} 0 0 {turn} {at(point)}'
                          for point in (across, edge['end'])]
            else:
                parts.append(f'A {radius:.4f} {radius:.4f} 0 {int(edge["sweep"] > math.pi)} '
                             f'{turn} {at(edge["end"])}')
        else:
            points = edge['points'] if edge['type'] != 'LINE' else []
            if points and np.linalg.norm(points[0] - edge['start']) > TOLERANCE:
                points = points[::-1]
            parts += [f'L {at(point)}' for point in [*points[1:-1], edge['end']]]
    return ' '.join(parts + ['Z'])
