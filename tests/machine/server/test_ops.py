"""Every action in the contract, through the local API's ops, on the fake machine."""
import pytest

from machine.contract import Action, ProblemKind, ProgramOutcome, State
from machine.server.ops import PREFIX, SOURCE_PAGE, OpNotConnected, OpRefused, op_name
from opcore import OpContext, OpDenied, OpInvalid, OpKind, OpNotFound
from tests.machine.helpers import LONG, SQUARE

PAGE_OPS = {'get_agent_info', 'get_status_report', 'get_diagnostics', 'take_control',
            'release_control', 'hold_jog'}
READING = {'get_agent_info', 'get_status_report', 'get_diagnostics'}


def as_input(program):
    return {'name': program.name, 'gcode': program.gcode, 'dialect': program.dialect}


class TestTheSetOfOps:

    def test_there_is_one_op_for_every_action_and_six_for_the_page(self, desk):
        names = {o.name for o in desk.agent.registry.all_ops()}
        assert names == {op_name(action) for action in Action} | PAGE_OPS

    def test_every_op_but_reading_about_the_agent_acts_on_the_machine(self, desk):
        kinds = {o.name: o.kind for o in desk.agent.registry.all_ops()}
        assert {kinds.pop(name) for name in READING} == {OpKind.READ}
        assert set(kinds.values()) == {OpKind.MACHINE}

    def test_an_action_op_takes_what_the_contract_takes(self, desk):
        schema = desk.agent.registry.get_op('machine_jog').input_model.model_json_schema()
        assert set(schema['properties']) == {'axis', 'distance', 'speed'}
        assert schema['additionalProperties'] is False

    def test_only_a_page_may_call(self, desk):
        for source in ('web', 'mcp', 'anything'):
            with pytest.raises(OpDenied):
                desk.agent.registry.run_op('machine_stop', {}, OpContext(source=source))
        assert desk.agent.registry.tool_definitions('mcp') == []
        assert len(desk.agent.registry.tool_definitions(SOURCE_PAGE)) == len(Action) + len(PAGE_OPS)

    def test_an_unknown_op(self, desk):
        with pytest.raises(OpNotFound):
            desk.run('machine_fly')

    def test_an_unknown_field_is_refused(self, desk):
        with pytest.raises(OpInvalid):
            desk.run('machine_jog', {'axis': 'x', 'distance': 1, 'speed': 10, 'extra': 1})

    def test_a_missing_field_is_refused(self, desk):
        with pytest.raises(OpInvalid):
            desk.run('machine_jog', {'axis': 'x'})


class TestEachAction:

    def test_jog_returns_the_status_once_accepted(self, desk):
        start = desk.status().position['x']
        result = desk.run('machine_jog', {'axis': 'x', 'distance': 1.0, 'speed': 20})
        assert result.state == State.MOVING
        assert desk.settle().position['x'] == pytest.approx(start + 1.0)

    def test_jog_cancel(self, desk):
        start = desk.status().position['x']
        desk.run('machine_jog', {'axis': 'x', 'distance': 5.0, 'speed': 20})
        desk.after(0.5)
        assert desk.run('machine_jog_cancel').state == State.READY
        assert 0 < desk.status().position['x'] - start < 5.0

    def test_home_one_axis_then_all(self, desk):
        assert desk.run('machine_home', {'axis': 'z'}).state == State.MOVING
        desk.settle()
        desk.run('machine_home')
        assert desk.settle().homed

    def test_set_work_zero(self, desk):
        desk.run('machine_jog', {'axis': 'x', 'distance': 1.0, 'speed': 20})
        desk.settle()
        result = desk.run('machine_set_work_zero', {'axes': ['x', 'y']})
        assert result.position['x'] == 0
        assert result.work_zero_set == {'x': True, 'y': True, 'z': False, 'a': False}

    def test_raise_z(self, ready):
        ready.run('machine_jog', {'axis': 'z', 'distance': -1.0, 'speed': 20})
        ready.settle()
        assert ready.run('machine_raise_z').state == State.MOVING
        top = ready.settle()
        assert top.machine_position['z'] == pytest.approx(top.capabilities.table['z'][1])

    def test_spindle_on_and_off(self, desk):
        assert desk.run('machine_spindle_on', {'rpm': 12000}).spindle.rpm == 12000
        assert desk.run('machine_spindle_off').spindle.on is False

    def test_run_pause_resume_override_stop(self, ready):
        assert ready.run('machine_run_program', as_input(LONG)).state == State.RUNNING
        ready.after(2.0)
        assert ready.run('machine_set_override', {'kind': 'feed', 'percent': 50}) \
            .overrides.feed == 50
        assert ready.run('machine_pause').state == State.PAUSED
        assert ready.run('machine_resume').state == State.RUNNING
        stopped = ready.run('machine_stop')
        assert stopped.state == State.READY
        assert stopped.spindle.on is False
        assert stopped.program.outcome == ProgramOutcome.STOPPED

    def test_a_program_runs_to_its_end(self, zeroed):
        ready = zeroed
        ready.run('machine_run_program', as_input(SQUARE))
        done = ready.settle()
        assert done.program.outcome == ProgramOutcome.FINISHED
        assert done.program.line_reached == done.program.total_lines

    def test_check_program_moves_nothing(self, zeroed):
        ready = zeroed
        before = ready.status().position
        assert ready.run('machine_check_program', as_input(SQUARE)).program.is_check
        done = ready.settle()
        assert done.program.outcome == ProgramOutcome.FINISHED
        assert done.position == before

    def test_unlock_clears_an_alarm(self, desk):
        desk.fake.press('E-stop')
        desk.fake.release('E-stop')
        assert desk.status().state == State.ALARM
        assert desk.run('machine_unlock').state == State.READY

    def test_the_board_passage(self, desk):
        settings = desk.run('machine_read_settings').settings
        assert settings and not any(s.differs for s in settings)
        desk.run('machine_save_settings')
        lines = desk.run('machine_send_raw', {'line': '$I'}).lines
        assert isinstance(lines, list)


class TestRefusals:

    def test_a_refusal_carries_the_reason_the_status_already_gave(self, desk):
        reason = desk.status().actions['raise_z'].reason
        assert reason
        with pytest.raises(OpRefused) as refused:
            desk.run('machine_raise_z')
        assert refused.value.message == reason
        assert refused.value.code == 'refused'
        assert refused.value.http_status == 409
        assert refused.value.details == {'action': 'raise_z'}

    def test_a_program_in_another_dialect_is_refused(self, ready):
        with pytest.raises(OpRefused):
            ready.run('machine_run_program', dict(as_input(SQUARE), dialect='mach3'))
        assert ready.status().state == State.READY

    def test_a_cut_that_would_leave_the_table_is_refused_with_the_edge(self, ready):
        """The table check, made by the machine and passed on as it is."""
        with pytest.raises(OpRefused, match='above the top of its travel'):
            ready.run('machine_run_program', as_input(SQUARE))


class TestProblems:
    """The fake machine's bad behaviour, seen through the ops."""

    def test_the_estop(self, ready):
        ready.run('machine_run_program', as_input(LONG))
        ready.after(1.0)
        ready.fake.press('E-stop')
        status = ready.status()
        assert status.state == State.ALARM
        assert status.problem.kind == ProblemKind.ESTOP
        for name, data in [('machine_unlock', None), ('machine_home', None),
                           ('machine_jog', {'axis': 'x', 'distance': 1, 'speed': 10})]:
            with pytest.raises(OpRefused):
                ready.run(name, data)

    def test_the_link_lost(self, ready):
        ready.fake.drop_link()
        status = ready.status()
        assert status.state == State.DISCONNECTED
        assert status.problem.kind == ProblemKind.LINK_LOST
        with pytest.raises(OpNotConnected) as refused:
            ready.run('machine_stop')
        assert refused.value.code == 'not_connected'
        # Ending a jog is always allowed, and there is simply nothing to end
        ready.run('machine_jog_cancel')
        ready.fake.restore_link()
        assert ready.status().state != State.DISCONNECTED

    def test_a_program_line_the_machine_refuses(self, zeroed):
        ready = zeroed
        ready.fake.fail_program_at(5)
        ready.run('machine_run_program', as_input(SQUARE))
        failed = ready.settle()
        assert failed.program.outcome == ProgramOutcome.FAILED
        assert failed.problem.kind == ProblemKind.PROGRAM_ERROR
        assert failed.problem.line == 5
        assert failed.spindle.on is False

    def test_a_limit_switch(self, ready):
        ready.run('machine_jog', {'axis': 'y', 'distance': 3.0, 'speed': 20})
        ready.after(0.5)
        ready.fake.press('Y limit')
        status = ready.status()
        assert status.state == State.ALARM
        assert status.problem.kind == ProblemKind.LIMIT
        assert status.position_trusted is False

    def test_a_jog_off_the_table_is_a_problem_not_an_error(self, ready):
        result = ready.run('machine_jog', {'axis': 'x', 'distance': 500.0, 'speed': 20})
        assert result.state == State.READY
        assert result.problem.kind == ProblemKind.OFF_TABLE

    def test_homing_that_does_not_find_its_switch(self, desk):
        desk.fake.fail_next('home')
        desk.run('machine_home')
        failed = desk.settle()
        assert failed.problem.kind == ProblemKind.HOMING_FAILED
