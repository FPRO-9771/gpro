"""Onshape's feature JSON: sketches, extrudes, the shapes that go in them, and a whole plate.

Everything here takes inches; Onshape is sent sketch geometry in metres. The
format is described in plans/onshape-json/README.md.
"""
import math
from typing import Dict, List

from onshape_export.shape import Cut, Shape, overlapping

INCH = 0.0254
TOP, FRONT, RIGHT = 'JDC', 'JCC', 'JEC'     # the three default planes


# --- Sketch shapes. Each returns a list of entities; ids must be unique in a sketch ---

def _segment(name, geometry, start, end):
    return {'btType': 'BTMSketchCurveSegment-155', 'entityId': name,
            'startPointId': f'{name}.start', 'endPointId': f'{name}.end',
            'startParam': start, 'endParam': end, 'isConstruction': False, 'geometry': geometry}


def _circle_geometry(x, y, radius):
    return {'btType': 'BTCurveGeometryCircle-115', 'xCenter': x * INCH, 'yCenter': y * INCH,
            'radius': radius * INCH, 'xDir': 1.0, 'yDir': 0.0, 'clockwise': False}


def line(name, a, b):
    length = math.dist(a, b)
    return [_segment(name, {
        'btType': 'BTCurveGeometryLine-117', 'pntX': a[0] * INCH, 'pntY': a[1] * INCH,
        'dirX': (b[0] - a[0]) / length, 'dirY': (b[1] - a[1]) / length}, 0.0, length * INCH)]


def arc(name, a, b, center, clockwise=False):
    """From a to b. Onshape's arcs run counterclockwise, so a clockwise one is sent backwards."""
    first, last = (b, a) if clockwise else (a, b)
    start, end = (math.atan2(p[1] - center[1], p[0] - center[0]) for p in (first, last))
    if end <= start:
        end += 2 * math.pi
    return [_segment(name, _circle_geometry(*center, math.dist(a, center)), start, end)]


def circle(name, x, y, diameter):
    return [{'btType': 'BTMSketchCurve-4', 'entityId': name, 'centerId': f'{name}.center',
             'isConstruction': False, 'geometry': _circle_geometry(x, y, diameter / 2)}]


def polygon(name, points):
    return [entity for i, a in enumerate(points)
            for entity in line(f'{name}_{i}', a, points[(i + 1) % len(points)])]


# --- Features ---

def _feature(**fields):
    return {'btType': 'BTFeatureDefinitionCall-1406', 'feature': fields}


def _enum(parameter, enum_name, value):
    return {'btType': 'BTMParameterEnum-145', 'parameterId': parameter,
            'enumName': enum_name, 'value': value}


def _boolean(parameter, value):
    return {'btType': 'BTMParameterBoolean-144', 'parameterId': parameter, 'value': value}


def _queries(parameter, query):
    return {'btType': 'BTMParameterQueryList-148', 'parameterId': parameter, 'queries': [query]}


def sketch(name, plane, entities):
    return _feature(
        btType='BTMSketch-151', featureType='newSketch', name=name, constraints=[], entities=entities,
        parameters=[_queries('sketchPlane', {
            'btType': 'BTMIndividualQuery-138', 'deterministicIds': [plane]})])


def extrude(name, sketch_name, depth, remove=False, backwards=False):
    """A new part from a sketch, or with ``remove`` a cut in the parts already there.

    Shapes inside a new part's outline are left as holes. ``backwards`` goes
    against the way the plane faces (Top +Z, Front -Y, Right +X).
    """
    parameters = [
        _enum('bodyType', 'ExtendedToolBodyType', 'SOLID'),
        _enum('operationType', 'NewBodyOperationType', 'REMOVE' if remove else 'NEW'),
        _queries('entities', {
            'btType': 'BTMIndividualSketchRegionQuery-140',
            'featureId': '{{' + sketch_name + '}}', 'filterInnerLoops': not remove}),
        _enum('endBound', 'BoundingType', 'BLIND'),
        {'btType': 'BTMParameterQuantity-147', 'parameterId': 'depth', 'expression': f'{depth} in'}]
    if backwards:
        parameters.append(_boolean('oppositeDirection', True))
    if remove:
        parameters.append(_boolean('defaultScope', True))
    return _feature(btType='BTMFeature-134', featureType='extrude', name=name, parameters=parameters)


# --- A plate ---

def _loop(name: str, cut: Cut, origin) -> List[Dict]:
    def move(point):
        return point[0] - origin[0], point[1] - origin[1]

    if cut.edges is None:
        return circle(name, *move(cut.center), cut.diameter)
    return [entity for i, edge in enumerate(cut.edges) for entity in (
        arc(f'{name}_{i}', move(edge.start), move(edge.end), move(edge.center), edge.clockwise)
        if edge.center else line(f'{name}_{i}', move(edge.start), move(edge.end)))]


def _layers(cuts: List[Cut]) -> List[List[Cut]]:
    """Cuts of one depth, split so that none in a layer overlap. Shapes that
    overlap in one sketch would divide it, and leave pieces standing."""
    clashes = {}
    for i, j in overlapping(cuts):
        clashes.setdefault(j, set()).add(i)
    layers, layer_of = [], {}
    for i, cut in enumerate(cuts):
        taken = {layer_of[other] for other in clashes.get(i, ())}
        layer = next(n for n in range(len(cuts)) if n not in taken)
        if layer == len(layers):
            layers.append([])
        layers[layer].append(cut)
        layer_of[i] = layer
    return layers


def _bottom_left(cut: Cut):
    """The lowest X and Y of a loop, exactly."""
    if cut.edges is None:
        return cut.center[0] - cut.diameter / 2, cut.center[1] - cut.diameter / 2
    low = []
    for axis, facing in ((0, math.pi), (1, -math.pi / 2)):
        values = [edge.start[axis] for edge in cut.edges]
        for edge in cut.edges:
            if edge.center:
                # An arc reaches further than its ends if it passes the side facing this way
                first, last = ((edge.end, edge.start) if edge.clockwise else (edge.start, edge.end))
                start, end = (math.atan2(p[1] - edge.center[1], p[0] - edge.center[0]) for p in (first, last))
                if (facing - start) % math.tau < (end - start) % math.tau:
                    values.append(edge.center[axis] - math.dist(edge.start, edge.center))
        low.append(min(values))
    return tuple(low)


def plate_features(shape: Shape) -> List[Dict]:
    """
    The features of a flat part that has passed the guards: the plate with its
    holes, then a cut for each depth of pocket.

    The bottom left of the outline is at the origin and the top face, the one
    GPRO cuts from, is on the Top plane.
    """
    outline = shape.outlines[0]
    origin = _bottom_left(outline)

    def step(name, cuts, depth, remove=True, first=()):
        entities = [entity for i, cut in enumerate([*first, *cuts])
                    for entity in _loop(f'loop{i}', cut, origin)]
        return [sketch(f'{name} sketch', TOP, entities),
                extrude(name, f'{name} sketch', depth, remove=remove, backwards=True)]

    through, *more = _layers([cut for cut in shape.holes if cut.depth is None]) or [[]]
    features = step('Plate', through, shape.thickness, remove=False, first=[outline])
    for i, layer in enumerate(more, 1):
        features += step(f'More holes {i}', layer, shape.thickness)
    for depth in sorted({cut.depth for cut in shape.holes if cut.depth is not None}):
        for i, layer in enumerate(_layers([cut for cut in shape.holes if cut.depth == depth]), 1):
            features += step(f'Pocket {depth:g} deep' + (f' {i}' if i > 1 else ''), layer, depth)
    return features
