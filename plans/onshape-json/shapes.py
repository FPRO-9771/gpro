"""Onshape's feature JSON, in inches: sketches, extrudes and the shapes that go in them.

See README.md in this folder for the format. Sketch geometry is sent in metres.
"""
import json
import math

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


def save(path, name, features, volume=None):
    """The file send.py takes."""
    with open(path, 'w') as f:
        json.dump({'name': name, 'expected_volume_in3': volume, 'features': features}, f, indent=1)
        f.write('\n')
