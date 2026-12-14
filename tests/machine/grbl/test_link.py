"""The link, against the simulated board."""
import io
import time

import pytest

from machine.grbl import protocol
from machine.grbl.errors import (
    AbandonedError, AlarmError, CommandError, NoReplyError, NotConnectedError, TransportError,
)
from machine.grbl.link import Link
from machine.grbl.protocol import Feedback, StatusReport
from machine.grbl.sim import SimTransport, SimulatedGrbl


class Bench:
    def __init__(self, poll_seconds=None, **sim_options):
        self.sim = SimulatedGrbl(speed=20, **sim_options)
        self.transport = SimTransport(self.sim)
        self.records, self.traffic, self.lost = [], [], []
        self.log = io.StringIO()
        self.link = Link(self.transport, self.records.append, on_lost=self.lost.append,
                         traffic_log=self.log, poll_seconds=poll_seconds,
                         on_traffic=lambda direction, text: self.traffic.append((direction, text)))
        self.link.start()

    def wait_for(self, condition, seconds=2.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if condition():
                return True
            time.sleep(0.005)
        return False


@pytest.fixture
def bench():
    bench = Bench()
    yield bench
    bench.link.stop()


def test_send_returns_what_came_before_the_ok(bench):
    replies = bench.link.send('$I')
    assert all(isinstance(reply, Feedback) for reply in replies)
    assert any(reply.tag == 'BOARD' for reply in replies)


def test_an_error_is_raised_with_the_line_and_the_code(bench):
    with pytest.raises(CommandError) as error:
        bench.link.send('G1 X1')
    assert (error.value.line, error.value.code) == ('G1 X1', 22)


def test_real_time_bytes_get_through_while_a_line_waits(bench):
    """A dwell holds its ok back; a status request is still answered."""
    import threading
    waiting = threading.Thread(target=lambda: bench.link.send('G4 P20'))
    waiting.start()
    time.sleep(0.05)
    bench.link.realtime(protocol.STATUS_QUERY)
    assert bench.wait_for(lambda: any(isinstance(r, StatusReport) for r in bench.records))
    waiting.join(3)
    assert not waiting.is_alive()


def test_an_alarm_ends_the_line_that_was_waiting(bench):
    import threading
    failures = []

    def dwell():
        try:
            bench.link.send('G4 P600', timeout=5)
        except AlarmError as error:
            failures.append(error)

    waiting = threading.Thread(target=dwell)
    waiting.start()
    time.sleep(0.05)
    bench.sim.press('E')
    waiting.join(3)
    assert failures and failures[0].code == 10


def test_a_reset_ends_the_line_that_was_waiting_and_waits_for_the_greeting(bench):
    import threading
    failures = []

    def dwell():
        try:
            bench.link.send('G4 P600', timeout=5)
        except AlarmError as error:
            failures.append(error)

    waiting = threading.Thread(target=dwell)
    waiting.start()
    time.sleep(0.05)
    bench.link.reset()
    waiting.join(3)
    assert failures and failures[0].code is None


def test_no_reply_in_time_is_its_own_error(bench):
    with pytest.raises(NoReplyError):
        bench.link.send('G4 P600', timeout=0.05)


def test_a_pulled_cable_is_reported_once_and_ends_what_was_waiting(bench):
    bench.transport.unplug()
    assert bench.wait_for(lambda: bench.lost)
    assert len(bench.lost) == 1 and not bench.link.connected
    with pytest.raises(NotConnectedError):
        bench.link.send('$I')
    with pytest.raises(NotConnectedError):
        bench.link.realtime(protocol.STATUS_QUERY)


def test_a_cable_pulled_mid_line_fails_that_line():
    bench = Bench()
    import threading
    failures = []

    def dwell():
        try:
            bench.link.send('G4 P600', timeout=5)
        except TransportError as error:
            failures.append(error)

    waiting = threading.Thread(target=dwell)
    waiting.start()
    time.sleep(0.05)
    bench.transport.unplug()
    waiting.join(3)
    assert failures


def test_it_can_be_stopped_and_started_again(bench):
    bench.link.send('G21')
    bench.link.stop()
    bench.link.start()
    assert bench.link.send('G21') == []


def test_it_polls_for_status_when_asked_to():
    bench = Bench(poll_seconds=0.02)
    try:
        assert bench.wait_for(
            lambda: sum(isinstance(r, StatusReport) for r in bench.records) >= 3)
    finally:
        bench.link.stop()


def test_the_traffic_is_heard_in_full_and_logged_without_the_repeats(bench):
    bench.link.write('G21')
    for _ in range(4):
        bench.link.realtime(protocol.STATUS_QUERY)
        time.sleep(0.03)
    bench.link.note('pressing X limit now')
    assert bench.wait_for(lambda: sum(t[1].startswith('<Idle') for t in bench.traffic) == 4)
    assert ('>', 'G21') in bench.traffic and ('<', 'ok') in bench.traffic
    assert ('#', 'pressing X limit now') in bench.traffic
    assert bench.traffic.count(('>', '?')) == 4
    log = bench.log.getvalue()
    assert log.count('<Idle') == 3, 'the fourth said the same as the third'
    assert '> ?' not in log
    assert '> G21' in log and '# pressing X limit now' in log


def test_a_listener_that_fails_does_not_stop_the_reader():
    sim = SimulatedGrbl()
    link = Link(SimTransport(sim), lambda record: 1 / 0, poll_seconds=None)
    link.start()
    try:
        assert link.send('G21') == []
        assert link.send('G21') == []
    finally:
        link.stop()


# --- Giving up on a line (added for the mapper, unit 03) ---

def test_a_line_waiting_for_its_reply_can_be_given_up_on(bench):
    import threading

    bench.link.send('G21 G91 G1 X50 F300')
    caught = []

    def dwell():
        try:
            bench.link.send('G4 P60', timeout=None)     # its ok would come in a minute
        except AbandonedError as error:
            caught.append(error)

    thread = threading.Thread(target=dwell)
    thread.start()
    assert bench.wait_for(lambda: 'G4 P60' in bench.sim.lines)
    bench.link.realtime(protocol.STOP)
    bench.link.abandon('Stop was pressed')
    thread.join(2)
    assert caught and 'Stop was pressed' in caught[0].message
    bench.link.send('G90')      # and the link carries on: nothing is raised


def test_a_line_that_is_no_longer_wanted_is_never_sent(bench):
    with pytest.raises(AbandonedError):
        bench.link.send('G1 X50 F300', allowed=lambda: False)
    assert 'G1 X50 F300' not in bench.sim.lines
    bench.link.send('G21', allowed=lambda: True)
    assert 'G21' in bench.sim.lines


def test_giving_up_with_nothing_waiting_does_nothing(bench):
    bench.link.abandon()
    assert bench.link.send('G21') == []
