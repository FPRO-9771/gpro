"""The features a part becomes: right loops, right places, right depths."""
import math

import pytest

from onshape_export.features import INCH
from tests import factories as f
from onshape_export import export_part
from tests.onshape_export.parts import (
    TOOLS, TUBE, cut_off, cuts, drills, export, on_side, outline, tube)


def built(*jobs):
    """{feature name: feature} for a part that can be sent."""
    result = export(*jobs)
    assert result.features, result.problems
    return {feature['feature']['name']: feature['feature'] for feature in result.features}


def value(feature, parameter):
    return next((p.get('value', p.get('expression')) for p in feature['parameters']
                 if p['parameterId'] == parameter), None)


def circles(sketch):
    return sorted((round(e['geometry']['xCenter'] / INCH, 6), round(e['geometry']['yCenter'] / INCH, 6),
                   round(e['geometry']['radius'] * 2 / INCH, 6))
                  for e in sketch['entities'] if e['btType'] == 'BTMSketchCurve-4')


def ends(entity):
    g, params = entity['geometry'], (entity['startParam'], entity['endParam'])
    if 'pntX' in g:
        return [(g['pntX'] + t * g['dirX'], g['pntY'] + t * g['dirY']) for t in params]
    return [(g['xCenter'] + g['radius'] * math.cos(t), g['yCenter'] + g['radius'] * math.sin(t))
            for t in params]


def assert_closed(segments):
    """Every end of every segment meets exactly one other."""
    points = [point for segment in segments for point in ends(segment)]
    for point in points:
        assert sum(math.dist(point, other) < 1e-9 for other in points) == 2


def segments(sketch, loop):
    return [e for e in sketch['entities'] if e['entityId'].startswith(f'{loop}_')]


def test_a_plate_is_one_sketch_and_one_extrude():
    features = built(cuts(outline()), drills(f.grid(1, 1, 1, 1, 3, 2)))
    assert list(features) == ['Plate sketch', 'Plate']
    plate = features['Plate']
    assert value(plate, 'operationType') == 'NEW'
    assert value(plate, 'depth') == '0.25 in'
    assert value(plate, 'oppositeDirection') is True      # The top face stays on the Top plane


def test_holes_are_measured_from_the_corner_of_the_plate():
    sketch = built(cuts(outline()), drills(f.linear(1, 1.5, 'x+', 2, 2)))['Plate sketch']
    assert circles(sketch) == [(0.5, 1.0, 0.201), (2.5, 1.0, 0.201)]


def test_a_metric_drill():
    assert circles(built(cuts(outline()), drills(f.single(1, 1), tool_id=3))['Plate sketch']) == [
        (0.5, 0.5, pytest.approx(5 / 25.4, abs=1e-5))]


def test_rounded_outline_closes_and_starts_at_zero():
    edge = segments(built(cuts(outline(radius=0.5)))['Plate sketch'], 'loop0')
    assert len(edge) == 8
    assert_closed(edge)
    points = [point for segment in edge for point in ends(segment)]
    assert min(x for x, _ in points) == pytest.approx(0)
    assert max(x for x, _ in points) == pytest.approx(6 * INCH)


@pytest.mark.parametrize('direction', ['cw', 'ccw'])
def test_slot_with_round_ends(direction):
    """Half circles bulge outwards whichever way the path is drawn."""
    points = [f.straight(2, 2), f.straight(4, 2), f.arc_r(4, 3, 0.5, 'ccw'), f.straight(2, 3),
              f.arc_r(2, 2, 0.5, 'ccw')]
    if direction == 'cw':
        points = [f.straight(2, 2), f.arc_r(2, 3, 0.5, 'cw'), f.straight(4, 3), f.arc_r(4, 2, 0.5, 'cw'),
                  f.straight(2, 2)]
    slot = segments(built(cuts(outline(), f.line(*points, compensation='interior')))['Plate sketch'], 'loop1')
    assert_closed(slot)
    middles = []
    for e in slot:
        if 'radius' in e['geometry']:
            g, t = e['geometry'], (e['startParam'] + e['endParam']) / 2
            assert e['endParam'] - e['startParam'] == pytest.approx(math.pi)
            middles.append(round((g['xCenter'] + g['radius'] * math.cos(t)) / INCH + 0.5, 6))
    assert sorted(middles) == [1.5, 4.5]


def test_hexagon_across_flats():
    sketch = built(cuts(outline(), f.hexagon(0.5, f.single(3, 2))))['Plate sketch']
    sides = segments(sketch, 'loop1')
    assert_closed(sides)
    xs = [x / INCH + 0.5 for side in sides for x, _ in ends(side)]
    assert (min(xs), max(xs)) == (pytest.approx(2.75), pytest.approx(3.25))


def test_a_pocket_is_cut_down_from_the_top():
    bore = f.single(3.5, 2.5)
    features = built(cuts(f.circle(1, bore), f.circle(1.5, bore, depth=0.125), outline()))
    assert list(features) == ['Plate sketch', 'Plate', 'Pocket 0.125 deep sketch', 'Pocket 0.125 deep']
    pocket = features['Pocket 0.125 deep']
    assert (value(pocket, 'operationType'), value(pocket, 'depth')) == ('REMOVE', '0.125 in')
    assert value(pocket, 'oppositeDirection') is True
    assert circles(features['Pocket 0.125 deep sketch']) == [(3, 2, 1.5)]


def test_a_pocket_as_deep_as_the_sheet_is_a_hole():
    assert list(built(cuts(f.circle(1, f.single(3, 2), depth=0.25), outline()))) == ['Plate sketch', 'Plate']


def test_overlapping_holes_go_in_sketches_of_their_own():
    features = built(cuts(outline(), f.circle(1, f.linear(2, 2, 'x+', 0.5, 3))))
    assert circles(features['Plate sketch']) == [(1.5, 1.5, 1), (2.5, 1.5, 1)] or \
        len(circles(features['Plate sketch'])) == 1
    holes = [c for name, feature in features.items() if name.endswith('sketch') for c in circles(feature)]
    assert sorted(holes) == [(1.5, 1.5, 1), (2.0, 1.5, 1), (2.5, 1.5, 1)]
    assert value(features['More holes 1'], 'operationType') == 'REMOVE'


def test_round_part():
    """A disc: its edge is a circle, and 0,0 is the corner of the square round it."""
    sketch = built(cuts(f.circle(3, f.single(2, 2), compensation='exterior'), f.circle(1, f.single(2, 2))))[
        'Plate sketch']
    assert circles(sketch) == [(1.5, 1.5, 1), (1.5, 1.5, 3)]


def test_outline_that_bulges():
    """0,0 allows for an arc that reaches further than its ends."""
    shape = f.line(f.straight(2, 1), f.straight(4, 1), f.straight(4, 3), f.straight(2, 3),
                   f.arc_r(2, 1, 1, 'ccw'), compensation='exterior')
    edge = segments(built(cuts(shape))['Plate sketch'], 'loop0')
    assert min(x for e in edge for x, _ in ends(e)) == pytest.approx(1 * INCH)


# --- Tubes: the middle of the tube is on the Top and Front planes ---

def built_tube(made):
    result = export_part(made, TUBE, TOOLS)
    assert result.features, result.problems
    return {feature['feature']['name']: feature['feature'] for feature in result.features}


def plane(sketch):
    return sketch['parameters'][0]['queries'][0]['deterministicIds'][0]


def test_a_tube_is_its_section_run_along_its_length():
    made = built_tube(tube(length=12.0))

    assert list(made) == ['Tube section', 'Tube']
    assert plane(made['Tube section']) == 'JEC'     # Right: the end on the stop
    assert len(made['Tube section']['entities']) == 8   # Outside and inside
    corners = {(round(x / INCH, 4), round(y / INCH, 4))
               for entity in made['Tube section']['entities'] for x, y in ends(entity)}
    assert {(-1.0, -0.5), (1.0, 0.5), (-0.875, -0.375), (0.875, 0.375)} <= corners
    assert value(made['Tube'], 'depth') == '12.0 in'


def test_each_side_is_cut_through_one_wall_from_the_middle():
    hole = drills(f.single(3, 0.25))
    made = built_tube(tube(*[on_side(side, hole) for side in (1, 2, 3, 4)]))

    # Side: plane, where 0.25 from the fence is in the sketch, how far to the side, which way
    for side, on, y, reach, backwards in ((1, 'JDC', -0.75, '1.0 in', None), (2, 'JCC', -0.25, '2.0 in', None),
                                          (3, 'JDC', 0.75, '1.0 in', True), (4, 'JCC', 0.25, '2.0 in', True)):
        sketch, cut = made[f'Side {side} holes sketch'], made[f'Side {side} holes']
        assert plane(sketch) == on, side
        assert circles(sketch) == [(3.0, y, 0.201)], side
        assert value(cut, 'depth') == f'{float(reach[:3]) / 2} in', side
        assert value(cut, 'oppositeDirection') is backwards, side
        assert value(cut, 'operationType') == 'REMOVE'


def test_a_side_that_is_the_same_gets_the_other_sides_cuts_mirrored():
    made = built_tube(tube(on_side(1, drills(f.single(3, 0.25))), side3='same'))

    # 0.25 from the fence on side 1 is the same place through the tube on side 3
    assert circles(made['Side 1 holes sketch']) == circles(made['Side 3 holes sketch']) == [(3.0, -0.75, 0.201)]


def test_a_pocket_on_a_tube_starts_at_the_outside():
    made = built_tube(tube(on_side(4, cuts(f.circle(0.25, f.single(9, 0.5), depth=0.06)))))

    pocket = made['Side 4 pocket 0.06 deep']
    assert value(pocket, 'depth') == '0.06 in'
    assert (value(pocket, 'startOffset'), value(pocket, 'startOffsetDistance')) == (True, '0.94 in')
    assert value(pocket, 'startOffsetOppositeDirection') is True


def test_a_tube_ends_where_it_is_cut_off():
    ends_at_8 = [on_side(side, cuts(cut_off(8, across), cut_off(2, across, keep='end'), name=f'Ends {side}'))
                 for side, across in ((1, 2.0), (2, 1.0), (3, 2.0), (4, 1.0))]
    made = built_tube(tube(*ends_at_8, on_side(1, drills(f.single(3, 1), name='Hole')), length=12.0))

    assert value(made['Tube'], 'depth') == '6.0 in'
    assert circles(made['Side 1 holes sketch']) == [(1.0, 0.0, 0.201)]   # Measured from the new end
    assert [name for name in made if 'sketch' not in name] == ['Tube section', 'Tube', 'Side 1 holes']


def test_an_arc_on_a_side_that_is_seen_from_behind_still_closes():
    slot = f.line(f.straight(5, 0.3), f.straight(8, 0.3), f.arc_r(8, 0.7, 0.2, 'ccw'),
                  f.straight(5, 0.7), f.arc_r(5, 0.3, 0.2, 'ccw'), compensation='interior')
    made = built_tube(tube(on_side(4, cuts(slot))))

    assert_closed(segments(made['Side 4 holes sketch'], 'loop0'))
