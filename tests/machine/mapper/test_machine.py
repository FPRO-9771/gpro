"""``GrblMachine``: connecting, reconnecting, and translating down.

What it shares with the fake machine is in ``tests/machine/contract/``. The table
these cover is in ``plans/machine-control/03-mapper.md``, "Translating down".
"""
import time

import pytest

from machine.contract import (
    Action, Activity, MachineKind, ProblemKind, ProgramOutcome, RefusedError, State,
)
from machine.grbl.errors import TransportError
from machine.mapper.machine import GrblMachine
from machine.rig import Situation
from tests.machine.helpers import LONG
from tests.machine.mapper.conftest import settle, until


def test_no_board_is_a_state_with_a_plain_sentence_not_a_crash():
    def nothing_there():
        raise TransportError('No controller found on USB')

    machine = GrblMachine(nothing_there, retry_seconds=0.01).start()
    try:
        assert not machine.wait_until_connected(0.2)
        status = machine.status()
        assert status.state == State.DISCONNECTED
        assert status.problem.kind == ProblemKind.LINK_LOST
        assert 'not found' in status.problem.sentence
        assert status.problem.raw == 'No controller found on USB'
        with pytest.raises(RefusedError):
            machine.jog('x', 1, 30)
        machine.jog_cancel()
        assert isinstance(machine.board_log(), list)
    finally:
        machine.close()


def test_on_connecting_it_reads_what_the_board_is(machine):
    status = machine.status()
    assert status.board.kind == MachineKind.SIMULATED
    assert status.board.identity == 'grblHAL 1.1f.20261212 on PicoBOB (RP2040)'
    capabilities = status.capabilities
    assert capabilities.can_home
    assert capabilities.travel['x'] == pytest.approx(800 / 25.4)
    assert capabilities.travel['a'] is None
    assert capabilities.top_speed['z'] == pytest.approx(2500 / 25.4)
    assert capabilities.spindle_range == [6000.0, 24000.0]
    assert 'N' not in ''.join(machine.sim.lines[:3]), 'and sends nothing that moves'


def test_it_comes_back_by_itself_and_reads_the_board_again(machine):
    heard = []
    machine.subscribe(heard.append)
    machine.drop_link()
    assert machine.status().state == State.DISCONNECTED
    machine.restore_link()
    status = machine.status()
    assert status.state == State.READY and status.problem is None
    assert status.capabilities.can_home
    assert [s.state for s in heard if s.state == State.DISCONNECTED]


def test_a_board_found_moving_is_read_once_it_is_still(make_machine):
    machine = make_machine(Situation(moving=True))
    assert machine.status().state == State.MOVING
    assert not machine.status().capabilities.can_home, 'not yet asked: it would not answer'
    machine.stop()
    assert until(machine, lambda s: s.capabilities.can_home).state == State.READY


def test_jog_is_sent_in_millimetres_and_a_rotary_axis_in_degrees(make_machine):
    machine = make_machine(Situation(homed=True))   # trusted: not held to the careful speed
    machine.jog('x', 0.5, 20)
    settle(machine)
    machine.jog('a', 90, 720)
    settle(machine)
    jogs = [line for line in machine.sim.lines if line.startswith('$J')]
    assert jogs == ['$J=G91 G21 X12.7 F508', '$J=G91 G21 A90 F720']
    assert machine.status().position['a'] == 90


def test_a_jog_the_board_refuses_as_off_the_table_is_a_problem_not_an_error(make_machine):
    machine = make_machine(Situation(homed=True))
    machine.jog('z', 1, 30)
    status = machine.status()
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.OFF_TABLE
    assert 'error:15' in status.problem.raw and 'Jog target' in status.problem.raw


def test_set_work_zero_is_shown_at_once_and_agrees_with_the_board(machine):
    machine.jog('y', 0.3, 30)
    settle(machine)
    machine.set_work_zero(['y'])
    assert machine.status().position['y'] == 0
    assert 'G10 L20 P0 Y0' in machine.sim.lines
    machine.advance(1)
    assert machine.status().position['y'] == 0


def test_raise_z_names_its_units_since_a_program_may_have_left_inches(make_machine):
    machine = make_machine(Situation(homed=True, work_zero_set=True))
    machine.jog('z', -1, 60)
    settle(machine)
    machine.send_raw('G20')
    machine.raise_z()
    assert settle(machine).machine_position['z'] == pytest.approx(-1 / 25.4, abs=0.001)
    assert 'G21 G90 G53 G0 Z-1' in machine.sim.lines


def test_unlock_resets_the_board_first_when_it_will_not_unlock(machine):
    machine.press('X/Z limit')
    machine.release('X/Z limit')
    refuse_once = [True]
    system = machine.sim._system

    def stubborn(text):
        if text == '$X' and refuse_once:
            refuse_once.clear()
            return 9
        return system(text)

    machine.sim._system = stubborn
    machine.unlock()
    assert machine.status().state == State.READY
    assert machine.sim.lines.count('$X') == 2


def test_spindle_off_in_an_alarm_sends_nothing(machine):
    machine.press('E-stop')
    sent = len(machine.sim.lines)
    machine.spindle_off()
    assert machine.sim.lines[sent:] == []
    assert not machine.status().spindle.on


def test_spindle_off_while_a_program_runs_stops_the_program(machine):
    machine.run_program(LONG)
    until(machine, lambda s: s.spindle.on and s.program.line_reached >= 3)
    machine.spindle_off()
    status = machine.status()
    assert status.state == State.READY and not status.spindle.on
    assert status.program.outcome == ProgramOutcome.STOPPED


def test_send_raw_returns_what_the_board_said_and_a_bad_line_does_not_stick(machine):
    assert machine.send_raw('$I')[-1] == 'ok'
    assert any(line.startswith('[VER:') for line in machine.send_raw('$I'))
    assert machine.send_raw('this is not g-code') == ['error:2']
    machine.spindle_on(10000)
    assert machine.status().spindle.on, 'the board is taking G-code again'
    assert any('this is not g-code' in line for line in machine.board_log())


def test_settings_show_what_differs_from_the_saved_set(machine):
    machine.save_settings()
    machine.send_raw('$110=1234')
    changed = [setting for setting in machine.read_settings() if setting.differs]
    assert [(s.id, s.name, s.unit, s.value) for s in changed] == [
        ('$110', 'X-axis maximum rate', 'mm/min', '1234')]


def test_stop_during_homing_resets_the_board(machine):
    machine.home()
    machine.advance(0.5)
    machine.stop()
    status = machine.status()
    assert status.state == State.ALARM
    assert status.problem.kind == ProblemKind.HOMING_FAILED
    assert 'stopped' in status.problem.sentence
    assert not status.position_trusted
    assert '$HX' not in machine.sim.lines, 'the axes still to home were not sent'


def test_homing_goes_one_axis_at_a_time_in_the_profiles_order(machine):
    machine.home()
    assert settle(machine).homed
    assert [line for line in machine.sim.lines if line.startswith('$H')] == ['$HZ', '$HX', '$HY']


def test_homing_an_axis_with_no_switch_is_the_boards_to_refuse(machine):
    machine.home('a')
    status = settle(machine)
    assert status.state == State.READY
    assert status.problem.kind == ProblemKind.REFUSED and 'error:5' in status.problem.raw


def test_a_reset_it_did_not_ask_for_while_jogging_loses_the_position(make_machine):
    machine = make_machine(Situation(homed=True, work_zero_set=True))
    machine.jog('x', 5, 30)
    machine.advance(0.3)
    machine.send = None     # nothing of ours is sent from here
    machine.sim.feed(b'\x18')
    status = until(machine, lambda s: s.state == State.READY)
    assert not status.position_trusted and not any(status.work_zero_set.values())


def test_a_listener_hears_of_each_change_once(machine):
    heard = []
    machine.subscribe(heard.append)
    machine.advance(0.5)
    assert heard == [], 'a still machine has nothing new to say'
    machine.jog('x', 0.2, 30)
    settle(machine)
    assert heard[0].activity == Activity.JOGGING and heard[-1].state == State.READY
    assert heard[-1].actions[Action.JOG.value].allowed


def test_closing_lets_go_without_stopping_the_machine(machine):
    machine.jog('x', 5, 30)
    machine.close()
    time.sleep(0.05)
    assert machine.sim.state == 'Jog'
