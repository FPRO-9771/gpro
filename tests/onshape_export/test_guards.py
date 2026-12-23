"""Each guard, on a part that trips it, and that a good part trips none."""
from onshape_export import export_part
from onshape_export.guards import GUARDS, WARNING
from tests import factories as f
from tests.onshape_export.parts import SHEET, TOOLS, cuts, drills, export, found, outline, part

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
    assert set(found(cuts(outline()), material={**SHEET, 'form': 'tube', 'thickness': None})) == {'is_flat'}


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
