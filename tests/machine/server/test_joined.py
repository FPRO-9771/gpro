"""The joining test: the two halves of the agent, together for the first time.

The GPRO half was built on the fake machine. Here the same local API runs on
the mapper, on the simulated board: every layer of the agent but the cable.
Nothing in the GPRO half is changed to make this pass.
"""
import time

import pytest

from machine.contract import ProgramOutcome, State
from machine.mapper.simulated import SimulatedMachine
from machine.rig import Situation
from machine.server.agent import Agent
from machine.server.api import LocalApi
from machine.server.settings import new_settings
from tests.machine.helpers import SQUARE
from tests.machine.server.conftest import OTHER_TAB, SITE, Browser
from tests.machine.server.test_api import Stream
from tests.machine.server.test_ops import as_input

SPEED = 20.0   # how much faster than life the simulated board runs


# Two and a half minutes of cutting: all of it is in the board before the first
# move is over, so a board left alone would cut every inch of it.
LONG_CUT = 'G20 G90\nM3 S10000\nG1 X8 F10\nG1 X0\nG1 X8\nM5\nM30\n'


class Joined:

    def __init__(self, situation: Situation, speed: float = SPEED):
        self.machine = SimulatedMachine(situation=situation, speed=speed).start()
        self.agent = Agent(self.machine, new_settings(site=SITE)).start()
        self.api = LocalApi(self.agent, port=0).start()
        self.browser = Browser(self.api.port)

    def op(self, name, data=None):
        response, body = self.browser.op(name, data)
        return response.status, body

    def status(self):
        return self.browser.get('status')[1]['data']

    def until(self, reached, seconds: float = 20.0):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            status = self.status()
            if reached(status):
                return status
            time.sleep(0.02)
        raise AssertionError(f"Still {status['state']} ({status['activity']})")

    def close(self):
        self.agent.close()
        self.api.close()
        self.machine.close()


@pytest.fixture
def make_joined():
    made = []

    def make(situation: Situation = Situation(), speed: float = SPEED) -> Joined:
        joined = Joined(situation, speed)
        made.append(joined)
        return joined

    yield make
    for joined in made:
        joined.close()


def still(status) -> bool:
    return status['state'] not in ('moving', 'running')


def test_the_agent_says_it_is_simulated(make_joined):
    joined = make_joined()
    status, body = joined.op('get_agent_info')
    assert status == 200
    assert body['data']['agent']['machine_kind'] == 'simulated'


def test_home_jog_zero_and_run_a_program(make_joined):
    joined = make_joined()
    assert joined.op('machine_home')[0] == 200
    assert joined.until(lambda s: s['homed'] and still(s))['position_trusted']

    # Home is a corner of the table: away from it, into the table
    for axis, distance in (('x', -2.0), ('y', -2.0), ('z', -1.0)):
        assert joined.op('machine_jog', {'axis': axis, 'distance': distance, 'speed': 100})[0] == 200
        joined.until(lambda s: s['state'] == 'ready')
    status, body = joined.op('machine_set_work_zero', {'axes': ['x', 'y', 'z']})
    assert status == 200
    joined.until(lambda s: all(s['work_zero_set'][axis] for axis in 'xyz'))

    stream = Stream(joined.api.port)
    status, body = joined.op('machine_run_program', as_input(SQUARE))
    assert status == 200, body
    assert stream.next_of('status', lambda s: s['state'] == 'running')
    done = joined.until(lambda s: s['program'] and s['program']['outcome'] != 'running')
    stream.close()
    assert done['program']['outcome'] == ProgramOutcome.FINISHED.value
    assert done['spindle']['on'] is False


def test_a_refusal_comes_through_with_its_reason(make_joined):
    joined = make_joined()
    reason = joined.status()['actions']['raise_z']['reason']
    status, body = joined.op('machine_raise_z')
    assert (status, body['code'], body['message']) == (409, 'refused', reason)


def test_the_estop_and_the_link(make_joined):
    joined = make_joined()
    joined.machine.press('E-stop')
    alarm = joined.until(lambda s: s['state'] == 'alarm')
    assert alarm['problem']['kind'] == 'estop'
    assert joined.op('machine_unlock')[1]['code'] == 'refused'
    joined.machine.release('E-stop')
    joined.until(lambda s: s['actions']['unlock']['allowed'])
    assert joined.op('machine_unlock')[0] == 200
    joined.until(lambda s: s['state'] == 'ready')

    joined.machine.drop_link()
    assert joined.until(lambda s: s['state'] == 'disconnected')['problem']['kind'] == 'link_lost'
    assert joined.op('machine_spindle_on', {'rpm': 10000})[1]['code'] == 'not_connected'
    joined.machine.restore_link()
    joined.until(lambda s: s['state'] != 'disconnected')


def test_a_held_jog_moves_and_stops_when_the_page_goes_quiet(make_joined):
    # At the speed of life: the short jogs are timed for a real machine
    joined = make_joined(Situation(homed=True), speed=1.0)
    start = joined.status()['position']['x']
    held = {'axis': 'x', 'direction': 1, 'speed': 60}
    deadline = time.monotonic() + 0.6
    while time.monotonic() < deadline:
        assert joined.op('hold_jog', held)[0] == 200
        time.sleep(0.05)
    assert joined.status()['activity'] == 'jogging'
    # No more heartbeats, and no cancel: the dead man ends it
    stopped = joined.until(lambda s: s['state'] == 'ready', seconds=5.0)
    assert stopped['position']['x'] > start
    time.sleep(0.2)
    assert joined.status()['position']['x'] == pytest.approx(stopped['position']['x'], abs=1e-3)


def test_one_driver_on_the_joined_agent_too(make_joined):
    joined = make_joined()
    assert joined.op('take_control')[0] == 200
    other = Browser(joined.api.port, tab=OTHER_TAB)
    response, body = other.op('machine_spindle_on', {'rpm': 10000})
    assert (response.status, body['code']) == (409, 'conflict')
    assert other.op('machine_stop')[0].status == 200


class TestFoundBusy:
    """The board carries on by itself when the link drops (contract.md, "How
    actions behave"). When it is found again, the agent stops it."""

    def test_a_board_found_moving_when_the_agent_starts_is_stopped(self, make_joined):
        joined = make_joined(Situation(moving=True), speed=2.0)   # ten inches: 10 s here
        joined.agent.settle_found(20)
        still = joined.until(lambda s: s['state'] == 'ready', seconds=4.0)
        assert still['machine_position']['x'] < 5, 'it went on to the end of the move'
        time.sleep(0.2)
        assert joined.status()['position'] == still['position']

    def test_a_board_that_cut_on_alone_and_is_found_again(self, make_joined):
        """The agent lost the board with the cable still in, so the board kept
        its power and went on cutting. (The rig's ``drop_link`` is the other
        case, a pulled cable, where the board dies: here only the connection
        goes.)"""
        joined = make_joined(Situation(homed=True, work_zero_set=True), speed=5.0)
        status, body = joined.op('machine_run_program',
                                 {'name': 'long', 'gcode': LONG_CUT, 'dialect': 'grblhal'})
        assert status == 200, body
        joined.until(lambda s: s['state'] == 'running' and s['spindle']['on'])
        machine = joined.machine
        machine._transport.unplug()
        machine.ask()
        assert joined.status()['state'] == 'disconnected'
        assert machine.sim.state == 'Run' and machine.sim.spindle > 0, 'the board cut on'
        machine._transport.replug()
        machine._wake.set()
        machine.wait_until_connected()
        joined.agent.settle_found(20)
        # Left alone it would cut for another half a minute, even at this speed
        still = joined.until(lambda s: s['state'] in ('ready', 'alarm'), seconds=5.0)
        assert still['spindle']['on'] is False
        assert machine.sim.spindle == 0
        assert still['program']['outcome'] == 'failed'
        time.sleep(0.2)
        assert joined.status()['position'] == still['position']
