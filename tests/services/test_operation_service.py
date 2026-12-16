"""Tests for OperationService: ids, ordering and the G-code engine's shape."""
import pytest

from src.pattern_expander import expand_all_operations
from tests import factories as f
from web.ops.operations import OPERATION_LIST, dump_operations
from web.services.errors import InvalidError
from web.services.operation_service import OperationService

# Operations as projects stored them before parts and jobs, covering every
# shape the old editor wrote, including items written before a field existed.
LEGACY_DRILL = {
    'drill_holes': [
        {'id': 'a', 'type': 'single', 'x': 1, 'y': 1.5},
        {'id': 'b', 'type': 'pattern_linear', 'start_x': 2.0, 'start_y': 1.0,
         'axis': 'x', 'spacing': 0.5, 'count': 4},
        {'id': 'c', 'type': 'pattern_linear', 'start_x': 2.0, 'start_y': 5.0,
         'axis': 'y-', 'spacing': 0.75, 'count': 3},
        {'id': 'd', 'type': 'pattern_grid', 'start_x': 6.0, 'start_y': 6.0,
         'x_spacing': 1.0, 'y_spacing': 2.0, 'x_count': 3, 'y_count': 2},
        {'id': 'e', 'x': 9.0, 'y': 9.0},
    ],
    'circular_cuts': [], 'hexagonal_cuts': [], 'line_cuts': [],
}
LEGACY_CUT = {
    'drill_holes': [],
    'circular_cuts': [
        {'id': 'c1', 'type': 'single', 'center_x': 2.0, 'center_y': 2.0, 'diameter': 1.0},
        {'id': 'c2', 'type': 'single', 'center_x': 4.0, 'center_y': 2.0, 'diameter': 1.0,
         'compensation': 'interior', 'hold_time': 0, 'lead_in_mode': 'auto'},
        {'id': 'c3', 'type': 'pattern_linear', 'start_center_x': 2.0, 'start_center_y': 6.0,
         'axis': 'x', 'spacing': 2.0, 'count': 3, 'diameter': 0.5, 'compensation': 'exterior',
         'lead_in_mode': 'manual', 'lead_in_type': 'ramp', 'lead_in_approach_angle': 180},
    ],
    'hexagonal_cuts': [
        {'id': 'h1', 'type': 'single', 'center_x': 8.0, 'center_y': 8.0, 'flat_to_flat': 0.5,
         'compensation': 'none', 'lead_in_mode': 'manual', 'lead_in_type': 'trace'},
    ],
    'line_cuts': [
        {'id': 'l1', 'compensation': 'interior', 'points': [
            {'x': 4, 'y': 1, 'line_type': 'start'},
            {'x': 6, 'y': 1, 'line_type': 'arc', 'arc_center_x': 5, 'arc_center_y': 4,
             'arc_direction': 'cw'},
            {'x': 6, 'y': 3, 'line_type': 'straight'},
            {'x': 4, 'y': 3, 'line_type': 'arc', 'arc_center_x': 5, 'arc_center_y': 3},
            {'x': 4, 'y': 1, 'line_type': 'straight'},
        ]},
        {'id': 'l2', 'type': 'pattern_linear', 'axis': 'y-', 'spacing': 0.5, 'count': 3,
         'compensation': 'none', 'hold_time': 10, 'lead_in_mode': 'manual',
         'lead_in_type': 'ramp', 'lead_in_approach_angle': 270,
         'points': [{'x': 1, 'y': 9, 'line_type': 'start'},
                    {'x': 3, 'y': 9, 'line_type': 'straight'}]},
    ],
}


def convert(legacy, job_type):
    """What the migration does to one project's operations."""
    validated = OPERATION_LIST.validate_python(OperationService.from_engine(legacy))
    return OperationService.normalize(dump_operations(validated), job_type)


class TestNormalize:

    def test_gives_ids_to_operations_and_points(self):
        operations = f.stored([f.drill(f.single(1, 1), f.single(2, 2))], 'drill')

        assert operations[0]['id'].startswith('op_')
        assert [p['id'][:3] for p in operations[0]['points']] == ['pt_', 'pt_']
        assert operations[0]['points'][0]['id'] != operations[0]['points'][1]['id']

    def test_keeps_ids_and_replaces_repeats(self):
        operations = f.stored([
            f.drill({**f.single(1, 1), 'id': 'pt_same'}, {**f.single(2, 2), 'id': 'pt_same'},
                    id='op_mine'),
            f.drill(id='op_mine'),
        ], 'drill')

        assert operations[0]['id'] == 'op_mine'
        assert operations[1]['id'] not in ('op_mine', None)
        assert operations[0]['points'][0]['id'] == 'pt_same'
        assert operations[0]['points'][1]['id'] != 'pt_same'

    def test_does_not_change_what_it_is_given(self):
        given = dump_operations(OPERATION_LIST.validate_python([f.drill(f.single(1, 1))]))
        OperationService.normalize(given, 'drill')
        assert given[0]['id'] is None

    def test_cut_operations_are_put_in_run_order(self):
        operations = f.stored([
            f.line(f.straight(0, 0), label='1'), f.circle(1, label='2'),
            f.hexagon(1, label='3'), f.circle(2, label='4'), f.line(label='5'),
        ], 'cut')
        assert [o['label'] for o in operations] == ['2', '4', '3', '1', '5']

    @pytest.mark.parametrize('job_type, operation', [
        ('drill', f.circle(1)), ('drill', f.line()), ('cut', f.drill()),
    ])
    def test_rejects_an_operation_that_does_not_belong_in_the_job(self, job_type, operation):
        validated = dump_operations(OPERATION_LIST.validate_python([operation]))
        with pytest.raises(InvalidError):
            OperationService.normalize(validated, job_type)


class TestCopy:

    def test_copy_has_new_ids_and_the_same_content(self):
        original = f.stored([f.circle(1.0, f.single(1, 1), f.linear(2, 2, 'x+', 1, 3))], 'cut')
        copied = OperationService.copy(original)

        assert copied[0]['id'] != original[0]['id']
        assert all(c['id'] != o['id'] for c, o in zip(copied[0]['points'], original[0]['points']))
        assert OperationService.to_engine(copied)['circular_cuts'][0]['diameter'] == 1.0
        copied[0]['points'][0]['x'] = 99
        assert original[0]['points'][0]['x'] == 1


class TestToEngine:

    def test_drill_points_become_one_item_each(self):
        engine = OperationService.to_engine(f.stored([
            f.drill(f.single(1, 2), f.linear(3, 4, 'y-', 0.5, 6)),
            f.drill(f.grid(5, 6, 1, 2, 3, 4)),
        ], 'drill'))

        assert [{k: v for k, v in item.items() if k != 'id'} for item in engine['drill_holes']] == [
            {'type': 'single', 'x': 1, 'y': 2},
            {'type': 'pattern_linear', 'start_x': 3, 'start_y': 4,
             'axis': 'y-', 'spacing': 0.5, 'count': 6},
            {'type': 'pattern_grid', 'start_x': 5, 'start_y': 6,
             'x_spacing': 1, 'y_spacing': 2, 'x_count': 3, 'y_count': 4},
        ]
        assert engine['circular_cuts'] == engine['hexagonal_cuts'] == engine['line_cuts'] == []

    def test_rounded_corner_becomes_an_arc(self):
        operations = f.stored([
            f.line(f.straight(0, 0), f.straight(4, 0, corner_radius=0.5), f.straight(4, 3)),
        ], 'cut')

        [path] = OperationService.to_engine(operations)['line_cuts']

        assert [point['line_type'] for point in path['points']] == ['start', 'straight', 'arc', 'straight']
        assert (path['points'][1]['x'], path['points'][2]['y']) == pytest.approx((3.5, 0.5))
        assert all('corner_radius' not in point for point in path['points'])
        corner_id = operations[0]['points'][1]['id']
        ids = OperationService.path_point_ids(operations[0])
        assert ids[1] == ids[2] == corner_id
        assert len(ids) == 4
        assert OperationService.path_problems(operations[0]) == []

    def test_arc_by_radius_gets_its_centre(self):
        operations = f.stored([
            f.line(f.straight(0, 0), f.arc_r(2, 0, 1, 'cw'), f.arc_r(2, 2, 1, 'ccw'),
                   f.arc_r(4, 2, 2, 'cw', long_way=True)),
        ], 'cut')

        [path] = OperationService.to_engine(operations)['line_cuts']

        centers = [(point['arc_center_x'], point['arc_center_y']) for point in path['points'][1:]]
        assert centers[0] == pytest.approx((1, 0))    # Half circle
        assert centers[1] == pytest.approx((2, 1))    # Half circle
        assert centers[2] == pytest.approx((3, 2 + 3 ** 0.5))  # Clockwise the long way: centre on the left
        assert [point['arc_direction'] for point in path['points'][1:]] == ['cw', 'ccw', 'cw']
        assert OperationService.path_problems(operations[0]) == []

    def test_arc_radius_too_small_is_reported_and_drawn_straight(self):
        operations = f.stored([f.line(f.straight(0, 0), f.arc_r(3, 0, 1, 'cw'))], 'cut')

        [path] = OperationService.to_engine(operations)['line_cuts']
        [(point_id, message)] = OperationService.path_problems(operations[0])

        assert path['points'][1]['line_type'] == 'straight'
        assert point_id == operations[0]['points'][1]['id']
        assert 'at least 1.5"' in message

    def test_arc_by_centre_is_saved_by_radius(self):
        [operation] = f.stored([
            f.line(f.straight(0, 0), f.arc(1, 1, 1, 0), f.arc(3, 1, 2, 1, 'ccw'), f.arc(5, 1, 4.5, 5)),
        ], 'cut')

        quarter, half, bad = operation['points'][1:]
        assert (quarter['radius'], quarter['direction'], quarter['long_way']) == (1, 'cw', False)
        assert (half['radius'], half['direction'], half['long_way']) == (1, 'ccw', False)
        assert quarter['center_x'] is None and half['center_y'] is None
        # Its centre is not the same distance from both ends: left for validation to report
        assert (bad['center_x'], bad['center_y'], bad.get('radius')) == (4.5, 5, None)

    def test_arcs_by_radius_leaves_what_it_is_given_alone(self):
        stored = [{'type': 'line', 'points': [
            {'type': 'straight', 'x': 0, 'y': 0},
            {'type': 'arc', 'x': 1, 'y': 1, 'center_x': 1, 'center_y': 0, 'direction': None}]}]

        converted = OperationService.arcs_by_radius(stored)

        assert converted[0]['points'][1]['radius'] == 1
        assert stored[0]['points'][1]['center_x'] == 1
        assert OperationService.arcs_by_radius(None) == []

    def test_corner_that_cannot_be_rounded_is_reported_and_left_sharp(self):
        operations = f.stored([
            f.line(f.straight(0, 0), f.straight(1, 0, corner_radius=3), f.straight(1, 1)),
        ], 'cut')

        [path] = OperationService.to_engine(operations)['line_cuts']
        [(point_id, message)] = OperationService.path_problems(operations[0])

        assert len(path['points']) == 3
        assert point_id == operations[0]['points'][1]['id']
        assert 'too big' in message

    def test_circle_points_carry_the_operations_settings(self):
        engine = OperationService.to_engine(f.stored([
            f.circle(1.5, f.single(1, 2), f.linear(3, 4, 'x+', 2, 3), compensation='exterior',
                     hold_time=2, lead_in={'type': 'ramp', 'approach_angle': 180}),
        ], 'cut'))

        first, second = engine['circular_cuts']
        assert (first['center_x'], first['center_y'], first['type']) == (1, 2, 'single')
        assert (second['start_center_x'], second['start_center_y'], second['count']) == (3, 4, 3)
        for item in (first, second):
            assert item['diameter'] == 1.5
            assert item['compensation'] == 'exterior'
            assert item['hold_time'] == 2
            assert item['lead_in_mode'] == 'manual'
            assert item['lead_in_type'] == 'ramp'
            assert item['lead_in_approach_angle'] == 180

    def test_no_lead_in_means_the_shop_default(self):
        engine = OperationService.to_engine(f.stored([f.hexagon(0.5, f.single(1, 1))], 'cut'))

        assert engine['hexagonal_cuts'][0]['lead_in_mode'] == 'auto'
        assert 'lead_in_type' not in engine['hexagonal_cuts'][0]

    def test_line_is_one_path_starting_at_its_first_point(self):
        engine = OperationService.to_engine(f.stored([
            f.line(f.straight(0, 0), f.straight(2, 0), f.arc(2, 2, 2, 1, 'ccw'), f.arc(0, 2, 1, 2),
                   pattern={'axis': 'x+', 'spacing': 3, 'count': 2}),
        ], 'cut'))

        path = engine['line_cuts'][0]
        assert path['points'] == [
            {'x': 0, 'y': 0, 'line_type': 'start'},
            {'x': 2, 'y': 0, 'line_type': 'straight'},
            {'x': 2, 'y': 2, 'line_type': 'arc', 'arc_center_x': 2, 'arc_center_y': 1,
             'arc_direction': 'ccw'},
            {'x': 0, 'y': 2, 'line_type': 'arc', 'arc_center_x': 1, 'arc_center_y': 2},
        ]
        assert (path['type'], path['axis'], path['spacing'], path['count']) == (
            'pattern_linear', 'x+', 3, 2)

    def test_engine_expands_patterns_from_the_points(self):
        engine = OperationService.to_engine(f.stored([
            f.drill(f.single(1, 1), f.linear(2, 1, 'x-', 0.5, 3), f.grid(5, 5, 1, 1, 2, 2)),
        ], 'drill'))

        assert expand_all_operations(engine)['drill_points'] == [
            (1, 1), (2, 1), (1.5, 1), (1, 1), (5, 5), (6, 5), (5, 6), (6, 6)]

    def test_no_operations(self):
        assert OperationService.to_engine([]) == OperationService.to_engine(None) == {
            'drill_holes': [], 'circular_cuts': [], 'hexagonal_cuts': [], 'line_cuts': []}


class TestFromEngine:
    """The conversion the migration uses for projects' operations."""

    def test_neighbours_with_the_same_settings_share_an_operation(self):
        drill = convert(LEGACY_DRILL, 'drill')
        cut = convert(LEGACY_CUT, 'cut')

        assert [(o['type'], len(o['points'])) for o in drill] == [('drill', 5)]
        assert [(o['type'], len(o['points'])) for o in cut] == [
            ('circle', 2), ('circle', 1), ('hexagon', 1), ('line', 5), ('line', 2)]

    def test_points_keep_their_place_and_pattern(self):
        points = convert(LEGACY_DRILL, 'drill')[0]['points']

        assert [p['type'] for p in points] == ['single', 'linear', 'linear', 'grid', 'single']
        assert (points[1]['x'], points[1]['y'], points[1]['axis']) == (2.0, 1.0, 'x+')
        assert points[2]['axis'] == 'y-'
        assert (points[3]['x_count'], points[3]['y_spacing']) == (3, 2.0)

    def test_grid_running_backwards_starts_from_its_far_corner(self):
        legacy = {'drill_holes': [{
            'type': 'pattern_grid', 'start_x': 2.5, 'start_y': 2.25,
            'x_spacing': 0.5, 'y_spacing': -0.5, 'x_count': 15, 'y_count': 4}]}
        point = convert(legacy, 'drill')[0]['points'][0]

        assert (point['x'], point['y']) == (2.5, 0.75)
        assert (point['x_spacing'], point['y_spacing']) == (0.5, 0.5)
        before = expand_all_operations(legacy)['drill_points']
        after = expand_all_operations(
            OperationService.to_engine(convert(legacy, 'drill')))['drill_points']
        assert sorted(after) == sorted(before)

    def test_manual_lead_in_is_kept_and_auto_is_dropped(self):
        default, ramp, hexagon, path, row = convert(LEGACY_CUT, 'cut')

        assert default['lead_in'] is None
        assert ramp['lead_in'] == {'type': 'ramp', 'approach_angle': 180}
        assert hexagon['lead_in'] == {'type': 'trace', 'approach_angle': 90}
        assert path['lead_in'] is None
        assert row['lead_in'] == {'type': 'ramp', 'approach_angle': 270}

    def test_a_lead_in_stored_under_its_old_name_becomes_trace(self):
        old = {'circular_cuts': [{
            'id': 'c1', 'type': 'single', 'center_x': 1.0, 'center_y': 1.0, 'diameter': 0.5,
            'lead_in_mode': 'manual', 'lead_in_type': 'helical'}]}
        assert convert(old, 'cut')[0]['lead_in']['type'] == 'trace'

    def test_line_keeps_its_arcs_and_pattern(self):
        path, row = convert(LEGACY_CUT, 'cut')[3:]

        assert [p['type'] for p in path['points']] == [
            'straight', 'arc', 'straight', 'arc', 'straight']
        # An arc is kept by its radius: this one goes the long way round its centre
        first = path['points'][1]
        assert (first['radius'], first['direction'], first['long_way']) == (pytest.approx(10 ** 0.5), 'cw', True)
        assert first['center_x'] is None
        # A half circle with no direction can't be: which way it goes is not known
        second = path['points'][3]
        assert (second['center_x'], second['center_y'], second['direction']) == (5, 3, None)
        assert second.get('radius') is None
        assert path['pattern'] is None
        assert row['pattern'] == {'axis': 'y-', 'spacing': 0.5, 'count': 3}
        assert row['hold_time'] == 10

    @pytest.mark.parametrize('legacy, job_type', [(LEGACY_DRILL, 'drill'), (LEGACY_CUT, 'cut')])
    def test_engine_sees_the_same_operations_after_conversion(self, legacy, job_type):
        """Converting to operations and back gives the engine what it had before."""
        before = expand_all_operations(legacy)
        after = expand_all_operations(OperationService.to_engine(convert(legacy, job_type)))

        assert after['drill_points'] == before['drill_points']
        for name in ('circular_cuts', 'hexagonal_cuts'):
            assert after[name] == before[name]
        assert len(after['line_cuts']) == len(before['line_cuts'])
        for path_after, path_before in zip(after['line_cuts'], before['line_cuts']):
            assert path_after['points'] == path_before['points']
            for setting, default in (('compensation', 'none'), ('hold_time', 0),
                                     ('lead_in_mode', 'auto')):
                assert path_after[setting] == path_before.get(setting, default)
            if path_before.get('lead_in_mode') == 'manual':
                assert path_after['lead_in_type'] == path_before['lead_in_type']
                assert path_after['lead_in_approach_angle'] == path_before['lead_in_approach_angle']

    def test_empty_or_missing_lists(self):
        assert OperationService.from_engine({}) == []
        assert OperationService.from_engine(None) == []
        assert OperationService.from_engine({'drill_holes': None, 'line_cuts': []}) == []
