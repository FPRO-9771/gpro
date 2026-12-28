"""Each guard, on a part that trips it, and that a good part trips none."""
from onshape_export import export_part
from onshape_export.guards import GUARDS, WARNING, check
from onshape_export.shape import read_shape
from tests import factories as f
from tests.onshape_export.parts import (
    SHEET, TOOLS, TUBE, cut_off, cuts, drills, export, found, on_side, outline, part, tube, tube_found)

HOLE_ON_NARROW = f.circle(0.5, f.single(3, 0.5))
HOLE = f.circle(1.0, f.single(3.5, 2.5))


def test_a_good_part_has_no_problems():
    assert found(drills(f.grid(1, 1, 5, 3, 2, 2)), cuts(HOLE, outline(radius=0.5))) == {}


def test_every_problem_is_found_at_once_and_blocks():
    result = export(drills(f.single(1, 1), tool_id=None), cuts(HOLE), material=None)
    assert [p.guard for p in result.problems] == ['material_is_known', 'has_an_outline', 'drills_are_chosen']
    assert result.features is None


def test_every_guard_is_tested():
    source = open(__file__).read()
    assert [g.__name__ for g in GUARDS if f"'{g.__name__}'" not in source] == []


def test_a_part_already_in_onshape():
    result = export_part(part(cuts(outline())), SHEET, TOOLS, linked_to='Already there: link')
    assert [(p.guard, p.message) for p in result.problems] == [
        ('is_not_in_onshape_already', 'Already there: link')]
    assert result.features is None


def test_material():
    assert 'Choose the material' in found(cuts(outline()), material=None)['material_is_known'].message
    assert 'no thickness' in found(cuts(outline()), material={**SHEET, 'thickness': None})[
        'material_is_known'].message
    unsized = {**TUBE, 'wall_thickness': None}
    assert 'without all of its sizes' in {p.guard: p for p in check(read_shape(tube(), unsized, TOOLS))}[
        'material_is_known'].message


def test_no_outline():
    assert 'no outline' in found(cuts(HOLE))['has_an_outline'].message


def test_two_outlines_names_each_operation_once():
    result = export(cuts(outline(label='Plate'), f.circle(0.5, f.linear(2, 2, 'x+', 1, 3),
                                                         compensation='exterior', label='Discs')))
    said = [p for p in result.problems if p.guard == 'has_only_one_outline']
    assert sorted(p.message.split(' in ')[0] for p in said) == ['"Discs"', '"Plate"']
    assert all(p.job_id and p.operation_id for p in said)


def test_outside_cut_that_stops_part_way():
    assert set(found(cuts(outline(), f.circle(1, f.single(3, 2), compensation='exterior', depth=0.1)))) == {
        'outside_cuts_go_through'}


def test_drill_not_chosen():
    problem = found(cuts(outline()), drills(f.single(1, 1), tool_id=None))['drills_are_chosen']
    assert problem.job_id and 'Choose the drill' in problem.message


def test_open_path_is_reported_once():
    path = f.line(f.straight(2, 2), f.straight(3, 2), f.straight(3, 3), compensation='interior')
    assert set(found(cuts(outline(), path))) == {'paths_are_closed'}
    assert set(found(cuts(outline(), {**path, 'compensation': 'none'}))) == {'paths_are_closed'}


def test_path_with_no_inside():
    there_and_back = f.line(f.straight(2, 2), f.straight(3, 2), f.straight(2, 2), compensation='interior')
    bow_tie = f.line(f.straight(2, 2), f.straight(3, 3), f.straight(3, 2), f.straight(2, 3),
                     f.straight(2, 2), compensation='interior')
    for path in (there_and_back, bow_tie):
        assert 'paths_enclose_something' in found(cuts(outline(), path))


def test_cut_on_the_line():
    assert set(found(cuts(outline(), f.circle(1, f.single(3, 2), compensation='none')))) == {'tool_has_a_side'}


def test_a_mark_is_as_good_as_a_pocket():
    letter = f.line(f.straight(2, 3), f.straight(2, 2), f.straight(3, 2), compensation='none', depth=0.015)
    ring = f.circle(1, f.single(4.5, 2.5), compensation='none', depth=0.015)
    assert found(cuts(letter, ring, outline())) == {}


def test_a_mark_needs_a_tool_for_its_width():
    letter = f.line(f.straight(2, 3), f.straight(2, 2), f.straight(3, 2), compensation='none', depth=0.015)
    ring = f.circle(1, f.single(4.5, 2.5), compensation='none', depth=0.015)
    result = export({**cuts(letter, ring), 'tool_id': None}, cuts(outline(), name='Outline'))
    assert [p.guard for p in result.problems] == ['marks_have_a_tool'] * 2 and result.features is None


def test_a_mark_off_the_plate():
    letter = f.line(f.straight(2, 3), f.straight(2, 0.55), compensation='none', depth=0.015)
    assert set(found(cuts(letter, outline()))) == {'cuts_are_inside_the_outline'}


def test_a_mark_as_deep_as_the_stock_is_a_cut():
    letter = f.line(f.straight(2, 3), f.straight(2, 2), f.straight(3, 2), compensation='none',
                    depth=SHEET['thickness'])
    assert set(found(cuts(letter, outline()))) == {'paths_are_closed'}


def test_corner_that_cannot_be_rounded_names_its_point():
    problem = found(cuts(outline(radius=3)))['paths_can_be_drawn']
    assert problem.point_id


def test_cuts_and_the_outline():
    name = 'cuts_are_inside_the_outline'
    assert 'crosses' in found(cuts(outline()), drills(f.single(0.5, 2)))[name].message
    assert 'crosses' in found(cuts(outline()), drills(f.single(0.55, 2)))[name].message
    assert 'outside' in found(cuts(outline()), drills(f.single(9, 2)))[name].message
    notch = f.line(f.straight(0.5, 2), f.straight(1, 2), f.straight(1, 3), f.straight(0.5, 3),
                   f.straight(0.5, 2), compensation='interior')
    assert name in found(cuts(outline(), notch))
    assert name not in found(cuts(outline()), drills(f.single(0.7, 2)))


def test_overlaps_warn_but_do_not_block():
    result = export(cuts(outline(), HOLE, f.circle(1, f.single(4.0, 2.5))))
    assert [(p.guard, p.severity) for p in result.problems] == [('cuts_do_not_overlap', WARNING)]
    assert result.features


def test_a_counterbore_is_not_an_overlap():
    bore = f.circle(1.5, f.single(3.5, 2.5), depth=0.125)
    assert found(cuts(outline(), HOLE, bore)) == {}
    assert found(cuts(outline(), bore, HOLE)) == {}
    # The other way round, the pocket is cut out of nothing
    assert 'cuts_do_not_overlap' in found(cuts(outline(), {**HOLE, 'depth': 0.1}, {**bore, 'depth': None}))


def test_slots_that_share_an_edge_line_overlap():
    def slot(x):
        return f.line(f.straight(x, 2), f.straight(x + 1, 2), f.straight(x + 1, 3), f.straight(x, 3),
                      f.straight(x, 2), compensation='interior')
    assert 'cuts_do_not_overlap' in found(cuts(outline(), slot(2), slot(2.5)))


# --- Tubes ---

def test_a_good_tube_has_no_problems():
    assert tube_found(tube(on_side(1, drills(f.single(1, 1))), on_side(2, cuts(HOLE_ON_NARROW)),
                           side3='same')) == {}


def test_a_tube_needs_a_length_or_a_cut_across_every_side():
    holes = on_side(1, drills(f.single(1, 1)))
    assert 'no length' in tube_found(tube(holes, length=None))['tube_has_a_length'].message

    ends = [on_side(side, cuts(cut_off(8, 2.0 if side in (1, 3) else 1.0))) for side in (1, 2, 3, 4)]
    assert tube_found(tube(*ends, length=None)) == {}
    # On three sides only it is not an end, just a path that isn't closed
    assert set(tube_found(tube(*ends[:3], length=None))) == {'tube_has_a_length', 'paths_are_closed'}


def test_cuts_across_a_tube_that_leave_nothing():
    ends = [on_side(side, cuts(cut_off(8, across), cut_off(3, across, keep='end'),
                               cut_off(2, across), name=f'Ends {side}'))
            for side, across in ((1, 2.0), (2, 1.0), (3, 2.0), (4, 1.0))]
    assert 'leave nothing' in tube_found(tube(*ends))['tube_has_a_length'].message


def test_every_side_of_a_tube_has_to_be_decided():
    made = tube(on_side(1, drills(f.single(1, 1))))
    made['tube_sides'][3]['answer'] = None
    assert tube_found(made)['tube_sides_are_decided'].message.startswith('Side 4: nothing is decided')


def test_a_cut_on_a_tube_that_keeps_its_inside():
    disc = on_side(1, cuts(f.circle(0.5, f.single(1, 1), compensation='exterior')))
    assert set(tube_found(tube(disc))) == {'tube_cuts_are_holes'}


def test_a_cut_off_its_side_or_past_the_end():
    wide = on_side(2, cuts(f.circle(0.5, f.single(1, 0.9))))         # Side 2 is 1" across
    beyond = on_side(1, drills(f.single(13, 1)))
    assert 'goes off side 2' in tube_found(tube(wide))['tube_cuts_are_on_their_side'].message
    assert set(tube_found(tube(beyond))) == {'tube_cuts_are_on_their_side'}


def test_overlaps_on_a_tube_are_looked_for_a_side_at_a_time():
    same_place = [on_side(side, cuts(f.circle(0.5, f.single(3, 0.5)))) for side in (1, 2)]
    assert tube_found(tube(*same_place)) == {}

    twice = on_side(1, cuts(f.circle(0.5, f.single(3, 0.5)), f.circle(0.5, f.single(3.2, 0.5))))
    assert tube_found(tube(twice))['tube_cuts_do_not_overlap'].severity == 'warning'
