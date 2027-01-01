"""Tests for what tools say to Claude (web/mcp/render.py): short, one pattern, nothing lost."""
import json
import re
from xml.etree import ElementTree

import pytest

from tests import factories as f
from web.mcp.render import compact_schema, render
from web.ops import SOURCE_MCP, OpContext, run_op, tool_definitions
from web.ops.operations import OPERATION_LIST

MCP = OpContext(source=SOURCE_MCP, mentor=True)
TOOLS = {tool['name']: tool for tool in tool_definitions(SOURCE_MCP)}


def answer(name, /, **arguments):
    return render(name, run_op(name, arguments, MCP), arguments)


def descriptions(node):
    if isinstance(node, dict):
        if isinstance(node.get('description'), str):
            yield node['description']
        for value in node.values():
            yield from descriptions(value)
    elif isinstance(node, list):
        for item in node:
            yield from descriptions(item)


class TestLength:
    """If one of these fails, shorten the text (README-MCP.md, "What a tool says")."""

    @pytest.mark.parametrize('name', sorted(TOOLS))
    def test_descriptions_are_short(self, name):
        assert len(TOOLS[name]['description']) <= 140
        for text in descriptions(compact_schema(TOOLS[name]['inputSchema'])):
            assert len(text) <= 230, text

    def test_the_whole_list_is_short(self):
        total = sum(len(tool['description']) + len(json.dumps(compact_schema(tool['inputSchema'])))
                    for tool in TOOLS.values())
        assert total < 48_000

    def test_only_the_tools_that_save_operations_carry_their_schema(self):
        carrying = {name for name, tool in TOOLS.items()
                    if 'CircleOperation' in json.dumps(tool['inputSchema'])}
        assert carrying == {'update_job', 'save_part_jobs'}


class TestCompactSchema:

    def test_null_is_one_of_the_types(self):
        schema = compact_schema(TOOLS['set_tube_side']['inputSchema'])['properties']['answer']
        assert schema['type'] == ['string', 'null'] and schema['enum'] == ['none', 'same', None]

    def test_limits_and_defaults_are_kept(self):
        schema = compact_schema(TOOLS['create_tool']['inputSchema'])
        assert schema['properties']['size']['exclusiveMinimum'] == 0
        assert schema['properties']['size_unit']['default'] == 'in'
        assert schema['required'] == ['tool_type', 'size']

    def test_a_field_may_be_called_title(self):
        schema = compact_schema({'title': 'X', 'properties': {'title': {'title': 'T', 'type': 'string'}}})
        assert schema == {'properties': {'title': {'type': 'string'}}}


class TestAnswers:

    def test_operations_can_be_sent_back_as_they_were_read(self, app, sample_cut_job):
        sent = [
            f.circle(1.0, f.single(5.0, 5.0), f.linear(8, 5, 'x+', 1.5, 3), compensation='exterior',
                     depth=0.1, lead_in={'type': 'ramp', 'approach_angle': 180}),
            f.hexagon(0.5, f.single(0.0, 7.0)),
            f.line(f.straight(1, 1), f.straight(4, 1, 0.25), f.arc_r(4, 3, 1, 'ccw'), f.straight(1, 1)),
        ]
        run_op('update_job', {'job_id': sample_cut_job.id, 'operations': sent}, MCP)
        saved = run_op('get_job', {'job_id': sample_cut_job.id}, MCP).operations
        lines = answer('get_job', job_id=sample_cut_job.id).split('operations:\n')[1].splitlines()
        assert len(lines) == 3
        assert OPERATION_LIST.validate_python([json.loads(line) for line in lines]) == saved

    def test_compensation_is_said_even_when_it_is_the_default(self, app, sample_cut_job):
        assert '"compensation":"interior"' in answer('get_job', job_id=sample_cut_job.id)

    def test_a_write_answers_with_a_summary(self, app, sample_job):
        text = answer('update_job', job_id=sample_job.id, name='Holes')
        assert 'name: Holes' in text and 'op_' in text and '"points"' not in text
        part = answer('update_part', part_id=sample_job.part_id, name='Plate')
        assert 'name: Plate' in part and sample_job.id in part and '"points"' not in part

    def test_a_list_is_a_table_without_its_empty_columns(self, app, sample_part):
        lines = answer('list_parts').splitlines()
        assert lines[0].startswith('id|name|project|category|material_id')
        assert 'working_length' not in lines[0] and '|Test Part|' in lines[2]

    def test_an_empty_list_says_so(self, app):
        assert answer('list_materials') == 'none'

    def test_a_name_cannot_break_a_table(self, app, add_part):
        add_part('One | two\nthree')
        lines = answer('list_parts').splitlines()
        assert len(lines) == 3 and r'One \| two three' in lines[2]

    def test_a_material_has_its_parameters_and_the_list_says_which(self, app, sample_material):
        assert 'drill|0.125|1000|2|1|0.05|' in answer('get_material', material_id=sample_material.id)
        listed = answer('list_materials')
        assert 'drill 0.125; end_mill_1flute 0.125' in listed and '1000' not in listed

    def test_changing_parameters_answers_with_what_changed(self, app, sample_material, sample_tool):
        text = answer('update_cutting_params', changes=[{
            'material_id': sample_material.id, 'tool_type': 'drill', 'size': '0.125',
            'param': 'feed_rate', 'value': 3}])
        assert '|drill|0.125|1000|3|' in text and 'end_mill_1flute' not in text

    def test_validation_says_each_problem_once_and_where(self, app, sample_job):
        run_op('update_job', {'job_id': sample_job.id,
                              'operations': [f.drill(f.single(900, 1))]}, MCP)
        operation = run_op('get_job', {'job_id': sample_job.id}, MCP).operations[0]
        text = answer('validate_part', part_id=sample_job.part_id)
        assert text.startswith('valid: false')
        problems = [line for line in text.splitlines() if line.startswith('- error')]
        assert len(problems) == len(set(problems)) >= 1
        assert any(operation.id in line for line in problems)


class TestDrawing:

    def draw(self, job, *points, **arguments):
        run_op('update_job', {'job_id': job.id, 'operations': [f.drill(*points)]}, MCP)
        return ElementTree.fromstring(
            answer('preview_part', part_id=job.part_id, **arguments).split('\n', 1)[1])

    def test_it_is_still_a_drawing_with_its_ids(self, app, sample_job):
        svg = self.draw(sample_job, f.single(1, 1), f.single(2, 3))
        assert svg.tag.endswith('svg')
        assert [g.get('data-job') for g in svg.iter() if g.get('data-job')] == [sample_job.id]
        holes = [shape for shape in svg.iter() if shape.get('class') == 'pv-hole']
        assert len(holes) == 2 and all(hole.get('data-point') for hole in holes)
        assert not [shape for shape in svg.iter() if 'pv-grid' in shape.get('class', '')]

    @pytest.mark.parametrize('coords_mode', ['off', 'feature'])
    def test_a_grid_is_its_two_corners_and_a_count(self, app, sample_job, coords_mode):
        svg = self.draw(sample_job, f.grid(1, 2, 0.5, 0.5, 10, 4), coords_mode=coords_mode)
        group, = [g for g in svg.iter() if g.get('data-count')]
        assert group.get('data-count') == '40'
        holes = [shape for shape in group if shape.get('class') == 'pv-hole']
        across = sorted(float(hole.get('cx')) for hole in holes)
        down = sorted(float(hole.get('cy')) for hole in holes)
        assert across[1] - across[0] == 4.5 * 50 and down[1] - down[0] == 1.5 * 50
        assert len(group) == (2 if coords_mode == 'off' else 4)

    def test_full_detail_is_the_whole_drawing(self, app, sample_job):
        grid = f.grid(1, 2, 0.5, 0.5, 10, 4)
        svg = self.draw(sample_job, grid, detail='full')
        classes = [shape.get('class', '') for shape in svg.iter()]
        assert classes.count('pv-hole') == 40 and 'pv-grid' in classes
        assert not [shape for shape in svg.iter() if shape.get('data-count')]

    def test_a_large_full_drawing_says_its_size_until_confirmed(self, app, sample_job):
        run_op('update_job', {'job_id': sample_job.id, 'operations': [
            f.drill(f.grid(1, 1, 0.5, 0.5, 20, 20))]}, MCP)
        for name, ref in (('preview_part', {'part_id': sample_job.part_id}),
                          ('preview_job', {'job_id': sample_job.id})):
            warning = answer(name, **ref, detail='full')
            assert '<svg' not in warning and len(warning) < 500
            assert re.search(r'roughly \d+,000 tokens', warning) and 'full_confirmed' in warning
            assert answer(name, **ref, detail='full_confirmed').count('pv-hole"') == 400
            assert '<svg' in answer(name, **ref)

    def test_numbers_are_rounded(self, app, sample_job):
        text = ElementTree.tostring(self.draw(sample_job, f.single(1.23456, 1)), encoding='unicode')
        assert not re.search(r'c[xy]="\d+\.\d{3,}"', text)
