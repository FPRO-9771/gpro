"""One driver at a time, and a held jog button."""
import pytest

from machine.contract import Activity, ProblemKind, RefusedError, State
from machine.fake import FakeMachine, ManualClock
from machine.rig import Situation
from machine.server.drive import HEARTBEAT_SECONDS, NOT_THE_DRIVER, JogHold
from machine.server.ops import OpRefused
from opcore import OpConflict, OpDenied
from tests.machine.server.conftest import OTHER_TAB, TAB

JOG = {'axis': 'x', 'distance': 0.5, 'speed': 20}


class TestOneDriver:

    def test_nobody_drives_until_somebody_acts(self, desk):
        assert desk.run('get_agent_info').driver is None

    def test_the_first_page_to_act_holds_control(self, desk):
        desk.run('machine_jog', JOG)
        assert desk.run('get_agent_info', tab=OTHER_TAB).driver == TAB

    def test_another_tab_is_refused_and_told_why(self, desk):
        desk.run('machine_jog', JOG)
        desk.settle()
        with pytest.raises(OpConflict) as refused:
            desk.run('machine_jog', JOG, tab=OTHER_TAB)
        assert refused.value.message == NOT_THE_DRIVER
        assert desk.status().state == State.READY

    def test_any_tab_may_stop_pause_cancel_and_read(self, desk):
        desk.run('machine_jog', dict(JOG, distance=5.0))
        assert desk.run('machine_jog_cancel', tab=OTHER_TAB).state == State.READY
        desk.run('machine_stop', tab=OTHER_TAB)
        desk.run('machine_read_settings', tab=OTHER_TAB)
        assert desk.run('get_agent_info').driver == TAB

    def test_a_tab_takes_control_on_purpose(self, desk):
        desk.run('machine_jog', JOG)
        desk.settle()
        assert desk.run('take_control', tab=OTHER_TAB).driver == OTHER_TAB
        desk.run('machine_jog', JOG, tab=OTHER_TAB)
        with pytest.raises(OpConflict):
            desk.run('machine_spindle_on', {'rpm': 10000})

    def test_releasing_control_lets_the_next_page_have_it(self, desk):
        desk.run('take_control')
        desk.run('release_control', tab=OTHER_TAB)   # not the driver: nothing happens
        assert desk.run('get_agent_info').driver == TAB
        assert desk.run('release_control').driver is None
        desk.run('machine_spindle_on', {'rpm': 10000}, tab=OTHER_TAB)
        assert desk.run('get_agent_info').driver == OTHER_TAB

    def test_a_page_that_does_not_say_which_tab_it_is_cannot_drive(self, desk):
        with pytest.raises(OpDenied):
            desk.run('machine_jog', JOG, tab=None)
        desk.run('machine_stop', tab=None)   # but it can stop

    def test_a_refused_action_still_makes_the_page_the_driver(self, desk):
        """Control is about pages; whether the machine agrees is another matter."""
        with pytest.raises(OpRefused):
            desk.run('machine_raise_z')
        assert desk.run('get_agent_info').driver == TAB

    def test_streams_are_told_when_the_driver_changes(self, desk):
        mailbox = desk.agent.hub.open()
        mailbox.take(0)
        desk.run('take_control')
        assert f'"driver": "{TAB}"' in mailbox.take(0)['agent']


class Held:
    """A held jog on a fake machine, with the page's clock in the test's hands."""

    def __init__(self, situation=Situation(homed=True)):
        self.fake = FakeMachine(situation=situation, clock=ManualClock())
        self.now = 0.0
        self.hold = JogHold(self.fake, clock=lambda: self.now)
        self.step = self.fake.status().capabilities.held_jog_step

    def run(self, seconds: float, beating: bool, axis='x', direction=1, speed=120.0):
        """Let time pass 20 ms at a time; the page beats every 100 ms if held."""
        furthest_ahead = 0.0
        for tick in range(round(seconds / 0.02)):
            if beating and tick % 5 == 0:
                self.hold.beat(TAB, axis, direction, speed)
            self.hold.tick()
            furthest_ahead = max(furthest_ahead, self.handed_ahead(axis))
            self.fake.advance(0.02)
            self.now += 0.02
        return furthest_ahead

    def handed_ahead(self, axis='x') -> float:
        """How far the machine would still travel if nothing more were said."""
        end = self.fake._queue_end()[axis]
        return abs(end - self.fake.status().machine_position[axis])


@pytest.fixture
def held():
    held = Held()
    yield held
    held.fake.close()


class TestHoldingAJogButton:

    def test_it_moves_for_as_long_as_the_button_is_held(self, held):
        start = held.fake.status().position['x']
        held.run(2.0, beating=True)
        status = held.fake.status()
        assert status.activity == Activity.JOGGING
        # 120 inches a minute for two seconds, less a little for the top-ups
        assert status.position['x'] - start == pytest.approx(4.0, abs=0.5)

    def test_the_machine_is_never_handed_more_than_one_short_jog(self, held):
        assert held.run(2.0, beating=True) <= held.step + 1e-9

    def test_it_stops_when_the_heartbeats_stop(self, held):
        held.run(1.0, beating=True)
        held.run(HEARTBEAT_SECONDS + 0.1, beating=False)
        stopped = held.fake.status()
        assert stopped.state == State.READY
        assert not held.hold.holding
        held.run(0.5, beating=False)
        assert held.fake.status().position == stopped.position

    def test_letting_go_ends_it_at_once(self, held):
        held.run(0.5, beating=True)
        held.hold.release()
        assert held.fake.status().state == State.READY

    def test_the_other_way_and_another_axis(self, held):
        start = held.fake.status().position
        held.run(0.5, beating=True, axis='y', direction=1)
        held.run(0.5, beating=True, axis='y', direction=-1)
        end = held.fake.status().position
        assert end['x'] == start['x']
        assert end['y'] == pytest.approx(start['y'], abs=0.3)

    def test_a_rotary_axis_is_kept_ahead_by_time_not_by_inches(self, held):
        held.run(1.0, beating=True, axis='a', speed=600.0)
        assert held.fake.status().position['a'] == pytest.approx(10.0, abs=3.0)

    def test_at_the_edge_of_the_table_it_stops_asking(self, held):
        held.run(3.0, beating=True, direction=-1)   # home is the edge: nowhere to go
        status = held.fake.status()
        assert status.problem.kind == ProblemKind.OFF_TABLE
        assert status.machine_position['x'] == 0.0
        assert held.hold._hold.blocked

    def test_a_machine_that_refuses_says_so_on_the_first_beat(self, held):
        held.fake.press('E-stop')
        with pytest.raises(RefusedError):
            held.hold.beat(TAB, 'x', 1, 60.0)
        assert not held.hold.holding

    def test_an_alarm_part_way_ends_the_asking(self, held):
        held.run(0.5, beating=True)
        held.fake.press('E-stop')
        at = held.fake.status().position
        held.run(0.5, beating=True)
        assert held.fake.status().state == State.ALARM
        assert held.fake.status().position == at


class TestHoldJogOp:

    def test_the_op_starts_a_held_jog_and_cancel_ends_it(self, desk):
        result = desk.run('hold_jog', {'axis': 'x', 'direction': 1, 'speed': 60})
        assert result.activity == Activity.JOGGING
        assert desk.agent.hold.holding
        assert desk.run('machine_jog_cancel').state == State.READY
        assert not desk.agent.hold.holding

    def test_only_the_driver_may_hold_a_jog(self, desk):
        desk.run('take_control')
        with pytest.raises(OpConflict):
            desk.run('hold_jog', {'axis': 'x', 'direction': 1, 'speed': 60}, tab=OTHER_TAB)

    def test_taking_control_ends_the_other_pages_held_jog(self, desk):
        desk.run('hold_jog', {'axis': 'x', 'direction': 1, 'speed': 60})
        desk.run('take_control', tab=OTHER_TAB)
        assert not desk.agent.hold.holding
        assert desk.status().state == State.READY

    def test_stop_ends_a_held_jog(self, desk):
        desk.run('hold_jog', {'axis': 'x', 'direction': 1, 'speed': 60})
        desk.run('machine_stop', tab=OTHER_TAB)
        assert not desk.agent.hold.holding

    def test_a_refusal_reaches_the_page(self, desk):
        desk.fake.press('E-stop')
        with pytest.raises(OpRefused):
            desk.run('hold_jog', {'axis': 'x', 'direction': 1, 'speed': 60})

    def test_the_direction_is_one_way_or_the_other(self, desk):
        from opcore import OpInvalid
        with pytest.raises(OpInvalid):
            desk.run('hold_jog', {'axis': 'x', 'direction': 0, 'speed': 60})
