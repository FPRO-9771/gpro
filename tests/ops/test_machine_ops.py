"""AI never moves the machine: no machine op can be on the MCP allow list.

Two guards, either of which is enough:

- an op whose kind is ``OpKind.MACHINE`` is refused over MCP by the funnel,
  whatever the allow list says;
- no name of any op of the machine agent is on the allow list, and nothing on
  the list starts with the agent's prefix.

See ``plans/machine-control/README.md``, decision 9, and ``plans/mcp-access.md``.
"""
import pytest

from machine.fake import FakeMachine, ManualClock
from machine.server.agent import Agent
from machine.server.ops import PREFIX
from machine.server.settings import new_settings
from web.ops import SOURCE_MCP, SOURCE_WEB, OpContext, OpDenied, OpKind, all_ops, core
from web.ops.core import NoInput, OpOutput, is_allowed, op, run_op, tool_definitions
from web.ops.mcp_allowlist import MCP_ALLOWED_OPS


class Done(OpOutput):
    done: bool


@pytest.fixture
def agent_ops():
    fake = FakeMachine(clock=ManualClock())
    agent = Agent(fake, new_settings())
    yield agent.registry.all_ops()
    fake.close()


def test_no_op_of_the_machine_agent_is_on_the_allow_list(agent_ops):
    assert len(agent_ops) > 10
    assert not {o.name for o in agent_ops} & set(MCP_ALLOWED_OPS)


def test_nothing_on_the_allow_list_is_named_like_a_machine_action():
    assert not [name for name in MCP_ALLOWED_OPS if name.startswith(PREFIX)]


def test_no_op_of_the_site_that_acts_on_the_machine_is_on_the_allow_list():
    machine_ops = {o.name for o in all_ops() if o.kind is OpKind.MACHINE}
    assert not machine_ops & set(MCP_ALLOWED_OPS)


def test_a_machine_op_is_refused_over_mcp_even_if_the_list_names_it(monkeypatch):
    """The funnel does not trust the list with this."""
    monkeypatch.setattr(core.REGISTRY, '_ops', {})
    monkeypatch.setattr(core, 'MCP_ALLOWED_OPS', frozenset({'spin_spindle', 'read_dial'}))

    @op(name='spin_spindle', description='Start the spindle of the machine.',
        kind=OpKind.MACHINE, input=NoInput, output=Done)
    def spin_spindle(params, ctx):
        return {'done': True}

    @op(name='read_dial', description='Read a dial, to show the list is in force.',
        kind=OpKind.READ, input=NoInput, output=Done)
    def read_dial(params, ctx):
        return {'done': True}

    assert is_allowed('read_dial', SOURCE_MCP)
    assert not is_allowed('spin_spindle', SOURCE_MCP)
    assert [tool['name'] for tool in tool_definitions(SOURCE_MCP)] == ['read_dial']
    with pytest.raises(OpDenied):
        run_op('spin_spindle', {}, OpContext(source=SOURCE_MCP))
    assert run_op('spin_spindle', {}, OpContext(source=SOURCE_WEB)).done


def test_the_machine_agents_own_funnel_refuses_mcp_too(agent_ops):
    fake = FakeMachine(clock=ManualClock())
    registry = Agent(fake, new_settings()).registry
    assert registry.tool_definitions(SOURCE_MCP) == []
    for definition in agent_ops:
        with pytest.raises(OpDenied):
            registry.run_op(definition.name, {}, OpContext(source=SOURCE_MCP))
    fake.close()
