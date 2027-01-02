"""Tests for the op funnel: registration standards, policy and execution."""
from pathlib import Path

import pytest
from pydantic import Field

from web.ops import (
    HELPER_OPS, SOURCE_MCP, SOURCE_WEB, OpContext, OpDenied, OpInvalid, OpKind, OpNotFound,
    all_ops, is_allowed, run_op, tool_definitions,
)
from web.ops import core
from web.ops.core import NoInput, OpInput, OpOutput, op
from web.ops.mcp_allowlist import MCP_ALLOWED_OPS

WEB = OpContext(source=SOURCE_WEB)
MCP = OpContext(source=SOURCE_MCP)


class EchoInput(OpInput):
    text: str = Field(description='Text to echo back.')
    times: int = Field(default=1, ge=1, description='How many times to repeat it.')


class EchoOutput(OpOutput):
    text: str


@pytest.fixture
def scratch_registry(monkeypatch):
    """An empty registry, so tests can register ops without leaking them."""
    monkeypatch.setattr(core, '_REGISTRY', {})


def register_echo(**overrides):
    definition = dict(
        name='echo_text',
        description='Echo the given text back to the caller.',
        kind=OpKind.READ,
        input=EchoInput,
        output=EchoOutput,
    )
    definition.update(overrides)

    @op(**definition)
    def echo_text(params, ctx):
        return {'text': params.text * params.times}

    return echo_text


class TestRegistrationStandards:
    """op() refuses definitions that don't meet the tool-definition standard."""

    def test_valid_op_registers(self, scratch_registry):
        register_echo()
        assert [o.name for o in all_ops()] == ['echo_text']

    @pytest.mark.parametrize('name', ['echo', 'EchoText', 'echo-text', 'echo_text_2', ''])
    def test_rejects_bad_name(self, scratch_registry, name):
        with pytest.raises(ValueError, match='snake_case'):
            register_echo(name=name)

    def test_rejects_duplicate_name(self, scratch_registry):
        register_echo()
        with pytest.raises(ValueError, match='already registered'):
            register_echo()

    def test_rejects_missing_description(self, scratch_registry):
        with pytest.raises(ValueError, match='description'):
            register_echo(description='Echo.')

    def test_rejects_untyped_kind(self, scratch_registry):
        with pytest.raises(ValueError, match='OpKind'):
            register_echo(kind='read')

    def test_rejects_input_that_is_not_an_op_input(self, scratch_registry):
        with pytest.raises(ValueError, match='OpInput'):
            register_echo(input=dict)

    def test_rejects_output_that_is_not_an_op_output(self, scratch_registry):
        with pytest.raises(ValueError, match='OpOutput'):
            register_echo(output=EchoInput)

    def test_rejects_undocumented_input_field(self, scratch_registry):
        class Undocumented(OpInput):
            text: str

        with pytest.raises(ValueError, match='"text" needs a description'):
            register_echo(input=Undocumented)


class TestRunOp:
    """run_op() is the single execution path."""

    def test_validates_input_and_shapes_output(self, scratch_registry):
        register_echo()
        result = run_op('echo_text', {'text': 'ab', 'times': '2'}, WEB)
        assert isinstance(result, EchoOutput)
        assert result.text == 'abab'

    def test_unknown_op(self, scratch_registry):
        with pytest.raises(OpNotFound):
            run_op('no_such_op', {}, WEB)

    def test_missing_field_is_invalid(self, scratch_registry):
        register_echo()
        with pytest.raises(OpInvalid) as error:
            run_op('echo_text', {}, WEB)
        assert error.value.details[0]['field'] == 'text'

    def test_unknown_field_is_invalid(self, scratch_registry):
        register_echo()
        with pytest.raises(OpInvalid, match='surprise'):
            run_op('echo_text', {'text': 'a', 'surprise': 1}, WEB)

    def test_none_input_means_no_fields(self, scratch_registry):
        @op(name='ping_server', description='Check that the server is alive.',
            kind=OpKind.READ, input=NoInput, output=EchoOutput)
        def ping_server(params, ctx):
            return {'text': ctx.source}

        assert run_op('ping_server', None, WEB).text == 'web'

    def test_handler_output_must_match_output_model(self, scratch_registry):
        @op(name='break_shape', description='Returns the wrong output shape.',
            kind=OpKind.READ, input=NoInput, output=EchoOutput)
        def break_shape(params, ctx):
            return {'wrong': 'shape'}

        with pytest.raises(Exception):
            run_op('break_shape', {}, WEB)


class TestPolicy:
    """The MCP allow list is enforced in the funnel. Default deny."""

    def test_web_may_run_everything_but_the_helpers_ops(self):
        assert {o.name for o in all_ops() if not is_allowed(o.name, SOURCE_WEB)} == HELPER_OPS

    def test_mcp_may_run_only_the_allow_list(self):
        allowed = {o.name for o in all_ops() if is_allowed(o.name, SOURCE_MCP)}
        assert allowed == set(MCP_ALLOWED_OPS)

    def test_unknown_source_may_run_nothing(self):
        assert not any(is_allowed(o.name, 'somewhere_else') for o in all_ops())

    def test_new_op_is_denied_to_mcp_by_default(self, scratch_registry):
        register_echo()
        assert not is_allowed('echo_text', SOURCE_MCP)
        assert run_op('echo_text', {'text': 'a'}, WEB).text == 'a'
        with pytest.raises(OpDenied):
            run_op('echo_text', {'text': 'a'}, MCP)

    def test_denied_op_is_refused_before_input_is_looked_at(self, app):
        with pytest.raises(OpDenied):
            run_op('delete_material', {'not': 'even valid'}, MCP)

    def test_allowed_op_runs_over_mcp(self, app, sample_part):
        result = run_op('get_part', {'part_id': sample_part.id}, MCP)
        assert result.name == 'Test Part'

    def test_mcp_tool_list_is_exactly_the_allow_list(self):
        names = {tool['name'] for tool in tool_definitions(SOURCE_MCP)}
        assert names == set(MCP_ALLOWED_OPS)


class TestRegisteredOps:
    """Standards that must hold for the real registry."""

    def test_every_allow_list_name_is_a_real_op(self):
        registered = {o.name for o in all_ops()}
        assert set(MCP_ALLOWED_OPS) <= registered

    def test_ai_may_delete_only_parts_jobs_documents_and_things_to_buy(self):
        destructive = {o.name for o in all_ops() if o.kind is OpKind.DESTRUCTIVE}
        assert destructive & set(MCP_ALLOWED_OPS) == {
            'delete_part', 'delete_job', 'remove_document', 'delete_bought_item'}

    def test_ai_is_told_to_ask_before_anything_that_spends_onshape_calls(self):
        """And it is refused if it doesn't: tests/ops/test_onshape_mcp.py,
        tests/services/test_onshape_library.py and tests/services/test_print_service.py."""
        spend = {'upload_part_to_onshape', 'update_onshape_part', 'add_onshape_document', 'load_onshape_document',
                 'add_printed_parts', 'check_printed_parts'}
        onshape = {name for name in MCP_ALLOWED_OPS if 'onshape' in name or 'printed_part' in name} - {'get_printed_part'}
        assert spend <= onshape
        for definition in tool_definitions(SOURCE_MCP):
            if definition['name'] in spend:
                assert 'ASK THE USER FIRST' in definition['description']
                assert 'approved_calls' in definition['inputSchema']['properties']
            elif definition['name'] in onshape:
                assert 'Free.' in definition['description']

    def test_no_mentor_only_op_is_allowed_over_mcp(self):
        assert not {o.name for o in all_ops() if o.mentor_only} & set(MCP_ALLOWED_OPS)

    def test_every_op_exports_a_tool_definition(self):
        definitions = tool_definitions(SOURCE_WEB)
        assert len(definitions) == len(all_ops()) - len(HELPER_OPS) > 0
        for tool in definitions:
            assert tool['description']
            assert tool['inputSchema']['type'] == 'object'
            assert tool['outputSchema']['type'] == 'object'
            assert tool['inputSchema'].get('additionalProperties') is False
            for name, schema in tool['inputSchema'].get('properties', {}).items():
                assert schema.get('description'), f"{tool['name']}.{name}"

    def test_read_ops_are_marked_read_only(self):
        by_name = {tool['name']: tool for tool in tool_definitions(SOURCE_WEB)}
        assert by_name['get_part']['annotations']['readOnlyHint'] is True
        assert by_name['update_part']['annotations']['readOnlyHint'] is False
        assert by_name['delete_part']['annotations']['destructiveHint'] is True


class TestRoutesUseOps:
    """Routes are callers of the funnel. They must not reach around it."""

    ROUTES = Path(__file__).resolve().parents[2] / 'web' / 'routes'

    def test_no_route_imports_a_service_or_model(self):
        offenders = [
            path.name for path in self.ROUTES.glob('*.py')
            if 'web.services' in path.read_text() or 'web.models' in path.read_text()
        ]
        assert offenders == [], (
            f'{offenders} bypass the op funnel. Register an op in web/ops/ and call '
            'it with run_web_op / flash_op (see docs/architecture/README-OPS.md).'
        )

    def test_api_has_only_the_op_endpoints(self, app):
        api_rules = sorted(
            rule.rule for rule in app.url_map.iter_rules() if rule.rule.startswith('/api/')
        )
        assert api_rules == ['/api/ops', '/api/ops/<name>'], (
            'Do not add per-feature API routes. Register an op instead.'
        )
