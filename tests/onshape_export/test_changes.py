"""Working out what to change in Onshape. Above all: an entity's id never comes to mean another."""
import copy

import pytest

from onshape_export import export_part, export_update
from onshape_export.changes import INCH, adopt, as_sent, edited
from tests import factories as f
from tests.onshape_export.parts import SHEET, TOOLS, TUBE, cut_off, cuts, drills, on_side, outline, part, tube


def sent_as(made, material=SHEET):
    e = export_part(made, material, TOOLS)
    assert e.features, e.problems
    return as_sent(e.features, {d['feature']['name']: f'F{i}' for i, d in enumerate(e.features)}, e.keys, e.origin)


def update(before, after, material=SHEET):
    return updated(sent_as(before, material), after, material)


def updated(sent, after, material=SHEET):
    result = export_update(after, material, TOOLS, sent)
    assert result.update, result.problems
    return result.update


def holes(sent, name='Plate sketch'):
    """{entity id: (x, y, diameter)} of a sketch's circles, in inches."""
    feature = next(f['feature'] for f in sent['features'] if f['feature']['name'] == name)
    return {e['entityId']: tuple(round(e['geometry'][k] / INCH, 4) * (2 if k == 'radius' else 1)
                                 for k in ('xCenter', 'yCenter', 'radius'))
            for e in feature['entities'] if e['btType'] == 'BTMSketchCurve-4'}


def lines(sent, name='Plate sketch'):
    return {e['entityId'] for f in sent['features'] if f['feature']['name'] == name
            for e in f['feature']['entities'] if 'pntX' in e['geometry']}


def made(u):
    return [(change.action, change.name) for change in u.changes]


def plate(*points, tool_id=1, **edge):
    return part(cuts(outline(**edge)), drills(*points, tool_id=tool_id))


ROW = f.linear(1, 1, 'x+', 0.5, 8)


def test_nothing_changed_is_nothing_to_do():
    u = update(plate(ROW), plate(ROW))
    assert u.changes == [] and u.said == []


def test_the_same_holes_told_another_way_are_no_change():
    singles = [f.single(1 + 0.5 * i, 1) for i in reversed(range(8))]
    assert update(plate(ROW), plate(*singles)).changes == []


def test_moving_the_part_on_the_stock_is_no_change():
    moved = part(cuts(outline(x=1.75, y=0.8)), drills(f.linear(2.25, 1.3, 'x+', 0.5, 8)))
    assert update(plate(ROW), moved).changes == []


def test_another_hole_size_is_one_call_and_keeps_every_id():
    before = sent_as(plate(ROW))
    u = updated(before, plate(ROW, tool_id=2))
    assert made(u) == [('replace', 'Plate sketch')] and u.said == ['8 holes 0.201" to 0.125"']
    assert {k: v[:2] for k, v in holes(before).items()} == {k: v[:2] for k, v in holes(u.sent).items()}


def test_a_hole_added_in_front_takes_no_other_holes_id():
    """GPRO numbers cuts in order, so this renumbered them all, and mates jumped to other holes."""
    before = sent_as(plate(ROW))
    u = updated(before, plate(f.single(3, 3), ROW))
    after = holes(u.sent)
    assert all(after[k] == v for k, v in holes(before).items()) and len(after) == 9
    assert u.said == ['1 hole added']


def test_a_row_made_longer_at_its_start_keeps_the_others():
    before = sent_as(plate(f.linear(1.5, 1, 'x+', 0.5, 7)))
    after = holes(updated(before, plate(ROW)).sent)
    assert all(after[k] == v for k, v in holes(before).items()) and len(after) == 8


def test_a_moved_hole_is_still_that_hole():
    first, second = plate(ROW, f.single(3, 3)), plate(ROW, f.single(3.7, 3.2))
    second['jobs'][1]['operations'][0]['id'] = first['jobs'][1]['operations'][0]['id']
    before = sent_as(first)
    u = updated(before, second)
    moved = [k for k, v in holes(before).items() if v[:2] == (2.5, 2.5)]
    assert holes(u.sent)[moved[0]][:2] == (3.2, 2.7) and u.said == ['1 hole moved']


def test_the_id_of_a_deleted_hole_is_never_used_again():
    first = sent_as(plate(f.single(1, 1), f.single(2, 1)))
    gone = next(k for k, v in holes(first).items() if v[:2] == (1.5, 0.5))
    second = updated(first, plate(f.single(1, 1))).sent
    third = updated(second, plate(f.single(1, 1), f.single(4, 3))).sent
    fourth = updated(third, plate(f.single(1, 1))).sent
    fifth = updated(fourth, plate(f.single(1, 1), f.single(4, 2))).sent
    new = [set(holes(s)) - set(holes(first)) for s in (third, fifth)]
    assert gone not in new[0] | new[1] and len(new[0] | new[1]) == 2


def test_a_plate_that_grows_to_the_left_stays_where_it_is_in_the_robot():
    first, second = plate(ROW, x=0.5, width=6), plate(ROW, x=0.25, width=6.25)
    second['jobs'][0]['operations'][0]['id'] = first['jobs'][0]['operations'][0]['id']
    before = sent_as(first)
    u = updated(before, second)
    assert holes(u.sent) == holes(before) and lines(u.sent) == lines(before)
    assert u.said == ['outline or cutouts changed']


def test_a_corner_cut_off_the_outline_leaves_the_other_edges_their_ids():
    corners = [(0.5, 0.5), (6.5, 0.5), (6.5, 3.5), (5.5, 4.5), (0.5, 4.5), (0.5, 0.5)]
    chamfered = part(cuts(f.line(*[f.straight(*c) for c in corners], compensation='exterior')), drills(ROW))
    before = sent_as(plate(ROW))
    after = lines(updated(before, chamfered).sent)
    assert lines(before) < after and len(after) == 5


def pocket(depth):
    return part(cuts(outline(), f.circle(1, f.single(3, 2), depth=depth) if depth else f.circle(1, f.single(3, 2))))


def test_a_pocket_made_deeper_is_changed_and_not_made_again():
    u = update(pocket(0.1), pocket(0.15))
    assert made(u) == [('replace', 'Pocket 0.15 deep sketch'), ('replace', 'Pocket 0.15 deep')]
    assert u.said == ['depth 0.1" to 0.15"']


def test_a_pocket_taken_away_goes_before_its_sketch():
    u = update(pocket(0.1), part(cuts(outline())))
    assert made(u) == [('delete', 'Pocket 0.1 deep'), ('delete', 'Pocket 0.1 deep sketch')]
    assert [c.id for c in u.changes] == ['F3', 'F2']


def test_a_new_pocket_is_added():
    assert made(update(part(cuts(outline())), pocket(0.1))) == [
        ('add', 'Pocket 0.1 deep sketch'), ('add', 'Pocket 0.1 deep')]


def etched(x=2, depth=0.015):
    letter = f.line(f.straight(x, 3), f.straight(x, 2), f.straight(x + 1, 2), compensation='none', depth=depth)
    return part(cuts(outline(), letter))


def test_an_etched_label():
    plain, first = part(cuts(outline())), etched()
    u = update(plain, first)
    assert [change.action for change in u.changes] == ['add'] * 4 and u.said == ['pockets or etching changed']
    assert update(first, etched()).changes == []
    assert update(first, etched(x=2.5)).said == ['pockets or etching changed']
    gone = update(first, plain)
    assert [change.action for change in gone.changes] == ['delete'] * 4
    assert gone.said == ['pockets or etching changed']


def test_thickness():
    u = updated(sent_as(plate(ROW)), plate(ROW), {**SHEET, 'thickness': 0.125})
    assert made(u) == [('replace', 'Plate')] and u.said == ['thickness 0.25" to 0.125"']


def test_a_tube_cut_at_another_place_keeps_its_holes_ids():
    """A tube is drawn from its end, so every hole is somewhere new, half on another's old place."""
    def bar(start):
        ends = [on_side(s, cuts(cut_off(start, 1 if s in (2, 4) else 2, keep='end'))) for s in (1, 2, 3, 4)]
        return tube(on_side(1, drills(f.linear(2, 1, 'x+', 0.5, 6))), *ends)
    before = sent_as(bar(0.5), TUBE)
    u = updated(before, bar(1.0), TUBE)
    a, b = holes(before, 'Side 1 holes sketch'), holes(u.sent, 'Side 1 holes sketch')
    assert a.keys() == b.keys() and all(b[k][0] == pytest.approx(a[k][0] - 0.5) for k in a)


def as_read(sent):
    """What Onshape gives back: the same features with much more in them."""
    return {'features': [{**copy.deepcopy(f['feature']), 'featureId': f['id'], 'nodeId': 'x', 'suppressed': False}
                         for f in sent['features']]}


def test_what_someone_did_in_onshape_is_noticed():
    sent = sent_as(plate(ROW))
    read = as_read(sent)
    read['features'].append({'featureId': 'X', 'name': 'Fillet 1', 'btType': 'BTMFeature-134', 'parameters': []})
    assert edited(sent, read) == []                     # Something added is nobody's business
    dragged = copy.deepcopy(read)
    dragged['features'][0]['entities'][-1]['geometry']['xCenter'] += 0.001
    assert edited(sent, dragged) == ['Plate sketch']
    dimensioned = copy.deepcopy(read)
    dimensioned['features'][0]['constraints'] = [{}]
    assert edited(sent, dimensioned) == ['Plate sketch']
    del read['features'][1]
    assert edited(sent, read) == ['Plate']


def test_a_part_sent_before_this_was_kept_is_taken_over_with_its_ids():
    before = sent_as(plate(ROW))
    taken = adopt(as_read(before), ['Plate sketch', 'Plate'])
    u = updated(taken, plate(f.single(3, 3), ROW))
    assert all(holes(u.sent)[k] == v for k, v in holes(before).items())
    assert made(u) == [('replace', 'Plate sketch')]
    assert adopt({'features': [{'featureId': 'X', 'name': 'Sketch 1'}]}, ['Plate']) is None
