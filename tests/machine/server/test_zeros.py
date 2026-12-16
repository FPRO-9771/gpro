"""The record of work zero, and the outbox that takes it to the site."""
from urllib.error import HTTPError, URLError

import pytest

from machine.contract import RefusedError, State  # noqa: F401
from machine.fake import FakeMachine, ManualClock
from machine.report import ReportJob, WorkZero
from machine.rig import Situation
from machine.server.agent import Agent
from machine.server.outbox import MOST_KEPT, Outbox
from machine.server.sender import RETRY_SECONDS, ReportSender
from machine.server.settings import new_settings
from opcore import OpError

LOCAL = 'http://localhost:5000'
HOMED = Situation(homed=True, has_probe=True)
JOB = ReportJob(part_id='part-7', job_id='job-12', part_name='Gusset', job_name='Holes',
                tool='1/8 drill')


@pytest.fixture
def shop(make_desk):
    """Homed, with a probe, for a site on this computer; the bit an inch down."""
    desk = make_desk(HOMED)
    desk.agent.settings = desk.settings.model_copy(update={'site': LOCAL})
    desk.run('machine_jog', {'axis': 'z', 'distance': -1, 'speed': 60})
    desk.settle()
    return desk


def records(desk, site=LOCAL):
    return [WorkZero.model_validate(item['data']) for item in desk.agent.outbox.waiting(site)]


def probe(desk, **changes):
    desk.run('machine_probe_z_zero', {'height': 0.75, 'max_travel': 1.0, **changes})


class TestEveryWayOfSettingZero:

    def test_by_eye(self, shop):
        shop.run('machine_jog', {'axis': 'x', 'distance': 3, 'speed': 60})
        shop.settle()
        shop.run('machine_set_work_zero', {'axes': ['x', 'y']})
        record, = records(shop)
        assert (record.x, record.y, record.z) == (3.0, 0.0, None)
        assert (record.xy_from, record.z_from) == ('by eye', None)
        assert record.agent_id == shop.settings.agent_id
        assert shop.agent.zeros.latest == record

    def test_at_a_place_by_its_name(self, shop):
        shop.run('machine_set_work_zero_at',
                 {'position': {'x': 4, 'y': 5}, 'came_from': 'Tube fence, left'})
        record, = records(shop)
        assert (record.x, record.y, record.xy_from) == (4, 5, 'Tube fence, left')

    def test_by_probe_once_it_has_ended_carrying_x_and_y(self, shop):
        shop.run('machine_set_work_zero_at',
                 {'position': {'x': 4, 'y': 5}, 'came_from': 'Tube fence, left'})
        shop.fake.place_puck(-1.4)
        probe(shop)
        assert len(records(shop)) == 1          # on its way
        shop.settle()
        record = records(shop)[-1]
        assert len(records(shop)) == 2
        assert (record.x, record.y, record.xy_from) == (4, 5, 'Tube fence, left')
        assert (record.z, record.z_from) == (pytest.approx(-2.15), 'probe')

    def test_the_same_z_probed_again_is_a_record_too(self, shop):
        shop.fake.place_puck(-1.4)
        for _ in range(2):
            probe(shop)
            shop.settle()
            shop.run('machine_jog', {'axis': 'z', 'distance': 0.1, 'speed': 60})
            shop.settle()
        assert [r.z for r in records(shop)] == [pytest.approx(-2.15)] * 2

    def test_with_a_job_loaded_it_is_the_parts_and_z_is_the_tools(self, shop):
        shop.agent.job = JOB
        shop.run('machine_set_work_zero', {'axes': ['x', 'y', 'z']})
        shop.agent.job = JOB.model_copy(update={'job_id': 'job-13', 'tool': '1/4 end mill'})
        shop.run('machine_set_work_zero', {'axes': ['x']})
        first, second = records(shop)
        assert (first.part_id, first.job_id, first.z_tool) == ('part-7', 'job-12', '1/8 drill')
        assert (second.job_id, second.z_tool) == ('job-13', '1/8 drill')  # Z was not set again


class TestWhatLeavesNoRecord:

    def test_a_machine_that_does_not_know_where_it_is(self, make_desk):
        desk = make_desk()
        desk.run('machine_set_work_zero', {'axes': ['x', 'y']})
        assert desk.agent.zeros.latest is None

    def test_a_refusal_by_the_rules_or_by_the_machine(self, shop):
        with pytest.raises(OpError):
            shop.run('machine_set_work_zero_at', {'position': {'x': 99}})
        shop.fake.fail_next('set_work_zero')
        shop.run('machine_set_work_zero', {'axes': ['x']})
        assert records(shop) == []

    def test_a_probe_that_touched_nothing(self, shop):
        shop.run('machine_set_work_zero', {'axes': ['z']})
        probe(shop, max_travel=0.5)
        shop.settle()
        assert [r.z_from for r in records(shop)] == ['by eye']

    def test_a_probe_stopped_before_it_set_anything(self, shop):
        shop.run('machine_set_work_zero', {'axes': ['z']})
        shop.fake.place_puck(-1.9)
        probe(shop)
        shop.after(1.0)
        shop.run('machine_stop')
        shop.settle()
        assert [r.z_from for r in records(shop)] == ['by eye']

    def test_a_refused_probe_is_not_waited_for(self, shop):
        shop.fake.place_puck(0)     # touching already
        with pytest.raises(OpError):
            probe(shop)
        shop.run('machine_set_work_zero', {'axes': ['z']})
        shop.run('machine_raise_z')
        shop.settle()
        assert [r.z_from for r in records(shop)] == ['by eye']


class TestAfterThePositionIsLost:

    def test_the_last_zero_is_still_offered_and_puts_it_back(self, shop):
        shop.run('machine_set_work_zero_at',
                 {'position': {'x': 4, 'y': 5}, 'came_from': 'Sheet corner'})
        assert shop.agent.report().work_zero == {'x': 4, 'y': 5}
        shop.fake.press('E-stop')
        shop.fake.release('E-stop')
        shop.run('machine_unlock')
        shop.run('machine_home')
        shop.settle()
        report = shop.agent.report()
        assert report.work_zero is None
        last = report.last_zero
        shop.run('machine_set_work_zero_at',
                 {'position': {'x': last.x, 'y': last.y}, 'came_from': last.xy_from})
        assert shop.agent.report().work_zero == {'x': 4, 'y': 5}


class TestKeptOnTheLaptop:

    def agent(self, folder, site=LOCAL):
        fake = FakeMachine(situation=HOMED, clock=ManualClock())
        return Agent(fake, new_settings(site=site, machine_key='k'), folder=folder)

    def test_both_outlive_the_agent(self, tmp_path):
        agent = self.agent(tmp_path)
        agent.machine.set_work_zero(['x'])
        agent.zeros.was_set(['x'], agent.machine.status(), 'by eye')
        again = self.agent(tmp_path)
        assert again.zeros.latest == agent.zeros.latest
        assert len(again.outbox.waiting(LOCAL)) == 1

    @pytest.mark.parametrize('text', ['not json', '{"id": 3}', '[]'])
    def test_a_spoiled_file_does_not_stop_the_agent(self, tmp_path, text):
        for name in ('outbox.json', 'work_zero.json'):
            (tmp_path / name).write_text(text)
        agent = self.agent(tmp_path)
        assert agent.zeros.latest is None and agent.outbox.waiting(LOCAL) == []

    def test_a_pretend_machines_zeros_are_not_for_the_live_site(self, tmp_path):
        agent = self.agent(tmp_path, site='https://cnc.fpro.team')
        agent.zeros.was_set(['x'], self._zeroed(agent), 'by eye')
        assert agent.zeros.latest is not None
        assert agent.outbox.waiting('https://cnc.fpro.team') == []

    def test_nor_are_those_made_for_a_local_one(self, tmp_path):
        agent = self.agent(tmp_path)
        agent.zeros.was_set(['x'], self._zeroed(agent), 'by eye')
        assert Outbox(tmp_path).waiting('https://cnc.fpro.team') == []

    @staticmethod
    def _zeroed(agent):
        agent.machine.set_work_zero(['x'])
        return agent.machine.status()


class Site:
    """The site's end: takes what it is sent, or fails as it is told to."""

    def __init__(self):
        self.taken, self.error = [], None

    def __call__(self, op, data):
        if self.error is not None:
            raise self.error
        self.taken.append(data['n'])


def http(code):
    return HTTPError('http://site', code, 'no', None, None)


class TestTheOutbox:

    @pytest.fixture
    def outbox(self, tmp_path):
        outbox = Outbox(tmp_path)
        for n in range(3):
            outbox.add(LOCAL, 'an_op', {'n': n})
        return outbox

    def test_sent_once_in_order(self, outbox, tmp_path):
        site = Site()
        assert outbox.send(LOCAL, site) and outbox.send(LOCAL, site)
        assert site.taken == [0, 1, 2]
        assert Outbox(tmp_path).waiting(LOCAL) == []

    @pytest.mark.parametrize('error', [URLError('down'), http(500), http(403), http(404)])
    def test_kept_while_the_site_cannot_take_it(self, outbox, error):
        site = Site()
        site.error = error
        assert not outbox.send(LOCAL, site)
        site.error = None
        assert outbox.send(LOCAL, site)
        assert site.taken == [0, 1, 2]

    def test_dropped_when_the_site_never_will(self, outbox):
        site = Site()
        site.error = http(400)
        assert outbox.send(LOCAL, site)

    def test_it_does_not_grow_for_ever(self):
        outbox = Outbox()
        for n in range(MOST_KEPT + 5):
            outbox.add(LOCAL, 'an_op', {'n': n})
        kept = outbox.waiting(LOCAL)
        assert len(kept) == MOST_KEPT and kept[0]['data']['n'] == 5

    def test_the_sender_tries_again_after_a_while(self, shop):
        shop.run('machine_set_work_zero', {'axes': ['x']})
        now, sent, down = [0.0], [], [True]

        def call(op, data):
            if down[0]:
                raise URLError('down')
            sent.append(op)

        sender = ReportSender(shop.agent, post=lambda report: None, call=call,
                              clock=lambda: now[0])
        sender.send_records()
        down[0] = False
        sender.send_records()
        assert sent == []                   # not hammered
        now[0] += RETRY_SECONDS
        sender.send_records()
        sender.send_records()
        assert sent == ['record_work_zero']
