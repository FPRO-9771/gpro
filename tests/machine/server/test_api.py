"""The local API over real HTTP: who may call it, and what comes back."""
import http.client
import json
import time

import pytest

from machine.contract import State
from machine.server.api import API, CLIENT_HEADER
from tests.machine.server.conftest import OTHER_TAB, SITE, TAB, Browser

JOG = {'axis': 'x', 'distance': 0.5, 'speed': 20}


class TestWhoMayCall:

    def test_the_site_is_answered(self, browser):
        response, body = browser.get('status')
        assert response.status == 200
        assert response.headers['Access-Control-Allow-Origin'] == SITE
        assert body['status'] == 'ok'
        assert body['data']['state'] == 'ready'

    @pytest.mark.parametrize('origin', [
        'https://evil.example', 'http://gpro.test', 'https://gpro.test.evil.example',
        'https://gpro.test:444', 'null', None])
    def test_any_other_origin_is_refused(self, api, ready, origin):
        for method, path, body in [('GET', f'{API}/status', None),
                                   ('GET', f'{API}/events', None),
                                   ('POST', f'{API}/ops/machine_jog', JOG),
                                   ('OPTIONS', f'{API}/ops/machine_jog', None)]:
            response, answer = Browser(api.port, origin=origin).request(method, path, body)
            assert response.status == 403, (method, path)
            assert 'Access-Control-Allow-Origin' not in response.headers
            assert answer['code'] == 'wrong_origin'
        assert ready.status().state == State.READY

    @pytest.mark.parametrize('host', ['evil.example', 'evil.example:8765', 'localhost',
                                      'localhost:1', '127.0.0.1.evil.example:8765'])
    def test_a_name_made_to_point_here_is_refused(self, api, browser, host):
        """A website can make its own name resolve to this computer. The Host
        header then gives it away."""
        response, answer = browser.request('GET', f'{API}/status', host=host)
        assert response.status == 403
        assert answer['code'] == 'wrong_host'

    def test_this_computer_by_name_or_number(self, api, browser):
        for name in ('localhost', '127.0.0.1', 'LOCALHOST'):
            response, _ = browser.request('GET', f'{API}/status', host=f'{name}:{api.port}')
            assert response.status == 200

    def test_the_site_address_may_be_written_with_a_slash(self, api):
        response, _ = Browser(api.port, origin=SITE.upper()).get('status')
        assert response.status == 200

    def test_it_listens_on_this_computer_only(self, api):
        assert api._server.server_address[0] == '127.0.0.1'


class TestTheAdvanceCheck:
    """What the browser asks before it will send a POST with JSON."""

    def test_the_site_is_told_it_may(self, browser):
        response, body = browser.request('OPTIONS', f'{API}/ops/machine_jog', headers={
            'Access-Control-Request-Method': 'POST',
            'Access-Control-Request-Headers': f'content-type, {CLIENT_HEADER.lower()}'})
        assert response.status == 204
        assert body is None
        assert response.headers['Access-Control-Allow-Origin'] == SITE
        assert 'POST' in response.headers['Access-Control-Allow-Methods']
        allowed = response.headers['Access-Control-Allow-Headers']
        assert 'Content-Type' in allowed and CLIENT_HEADER in allowed
        assert response.headers['Vary'] == 'Origin'

    def test_a_browser_that_asks_about_this_computer_is_told_yes(self, browser):
        response, _ = browser.request('OPTIONS', f'{API}/events', headers={
            'Access-Control-Request-Private-Network': 'true'})
        assert response.headers['Access-Control-Allow-Private-Network'] == 'true'


class TestOps:

    def test_an_op_runs_and_answers_in_the_sites_envelope(self, browser, ready):
        response, body = browser.op('machine_jog', JOG)
        assert response.status == 200
        assert response.headers['Content-Type'] == 'application/json'
        assert body['status'] == 'ok'
        assert body['data']['state'] == 'moving'
        assert ready.status().state == State.MOVING

    def test_a_refusal_is_an_error_with_its_reason(self, browser, ready):
        ready.fake.press('E-stop')
        response, body = browser.op('machine_jog', JOG)
        assert response.status == 409
        assert response.headers['Access-Control-Allow-Origin'] == SITE
        assert body == {'status': 'error', 'code': 'refused',
                        'message': ready.status().actions['jog'].reason,
                        'details': {'action': 'jog'}}

    def test_bad_input_names_the_field(self, browser):
        response, body = browser.op('machine_jog', {'axis': 'x', 'distance': 'far'})
        assert response.status == 400
        assert body['code'] == 'invalid_input'
        assert {'distance', 'speed'} <= {item['field'] for item in body['details']}

    def test_an_unknown_op(self, browser):
        response, body = browser.op('machine_fly')
        assert (response.status, body['code']) == (404, 'not_found')

    def test_the_tab_is_who_drives(self, api, browser, ready):
        browser.op('machine_jog', JOG)
        response, body = Browser(api.port, tab=OTHER_TAB).op('machine_spindle_on',
                                                              {'rpm': 10000})
        assert (response.status, body['code']) == (409, 'conflict')
        response, body = Browser(api.port, tab=OTHER_TAB).op('get_agent_info')
        assert body['data']['driver'] == TAB
        assert body['data']['agent']['agent_id'] == ready.settings.agent_id
        assert body['data']['agent']['machine_kind'] == 'fake'

    def test_a_tab_id_that_is_not_one(self, api):
        response, body = Browser(api.port, tab='x').op('machine_stop')
        assert (response.status, body['code']) == (400, 'invalid_input')

    def test_a_change_must_be_a_post(self, browser, ready):
        response, body = browser.get('ops/machine_spindle_on?rpm=10000')
        assert (response.status, body['code']) == (405, 'method_not_allowed')
        assert ready.status().spindle.on is False

    def test_a_change_must_be_json(self, browser, ready):
        """A form post needs no advance check from the browser, so it is not taken."""
        response, body = browser.request(
            'POST', f'{API}/ops/machine_spindle_on', raw=b'rpm=10000',
            headers={'Content-Type': 'application/x-www-form-urlencoded'})
        assert (response.status, body['code']) == (415, 'unsupported_media_type')
        response, body = browser.request(
            'POST', f'{API}/ops/machine_spindle_on', raw=b'{"rpm": 10000}',
            headers={'Content-Type': 'text/plain'})
        assert response.status == 415
        assert ready.status().spindle.on is False

    def test_a_body_that_is_not_json_or_not_an_object(self, browser):
        for raw in (b'{not json', b'[1, 2]', b'"text"'):
            response, body = browser.request('POST', f'{API}/ops/machine_stop', raw=raw)
            assert (response.status, body['code']) == (400, 'invalid_input')

    def test_nothing_else_is_served(self, browser):
        for method, path in [('GET', '/'), ('GET', '/machine/api'), ('GET', '/index.html'),
                             ('POST', '/machine/api/status'), ('POST', '/')]:
            response, body = browser.request(method, path, body={} if method == 'POST' else None)
            assert (response.status, body['code']) == (404, 'not_found'), (method, path)

    def test_one_connection_carries_several_requests(self, api, ready):
        connection = http.client.HTTPConnection('127.0.0.1', api.port, timeout=5)
        headers = {'Origin': SITE, CLIENT_HEADER: TAB, 'Content-Type': 'application/json'}
        for _ in range(3):
            connection.request('POST', f'{API}/ops/machine_fly', body=b'{}', headers=headers)
            assert connection.getresponse().read()
            connection.request('POST', f'{API}/ops/machine_jog_cancel', body=b'{}',
                               headers=headers)
            assert json.loads(connection.getresponse().read())['status'] == 'ok'
        connection.close()


class Stream:
    """An open event stream, read one event at a time."""

    def __init__(self, port: int):
        self.connection = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        self.connection.request('GET', f'{API}/events', headers={'Origin': SITE})
        self.response = self.connection.getresponse()

    def next(self):
        kind = data = None
        while True:
            line = self.response.fp.readline().decode().rstrip('\n')
            if line.startswith('event: '):
                kind = line[len('event: '):]
            elif line.startswith('data: '):
                data = json.loads(line[len('data: '):])
            elif line == '' and kind:
                return kind, data

    def next_of(self, wanted: str, reached=lambda data: True):
        while True:
            kind, data = self.next()
            if kind == wanted and reached(data):
                return data

    def close(self):
        self.response.close()
        self.connection.close()


@pytest.fixture
def stream(api):
    stream = Stream(api.port)
    yield stream
    stream.close()


class TestEvents:

    def test_a_stream_opens_with_the_present(self, stream, ready):
        assert stream.response.status == 200
        assert stream.response.headers['Content-Type'] == 'text/event-stream'
        assert stream.response.headers['Access-Control-Allow-Origin'] == SITE
        first = dict([stream.next(), stream.next()])
        assert first['status']['state'] == 'ready'
        assert first['agent']['agent']['agent_id'] == ready.settings.agent_id
        assert first['agent']['driver'] is None

    def test_it_follows_the_machine(self, stream, browser, ready):
        browser.op('machine_jog', JOG)
        # The page became the driver, then the machine moved
        assert stream.next_of('agent', lambda a: a['driver'])['driver'] == TAB
        assert stream.next_of('status', lambda s: s['state'] == 'moving')['activity'] == 'jogging'
        ready.settle()
        assert stream.next_of('status', lambda s: s['state'] == 'ready')

    def test_it_shows_a_problem(self, stream, ready):
        ready.fake.press('E-stop')
        alarm = stream.next_of('status', lambda s: s['state'] == 'alarm')
        assert alarm['problem']['kind'] == 'estop'
        assert alarm['actions']['jog']['allowed'] is False

    def test_a_slow_reader_gets_the_newest_not_every_one(self, api, ready):
        mailbox = ready.agent.hub.open()
        mailbox.take(0)
        ready.run('machine_jog', dict(JOG, distance=2.0))
        ready.settle()
        waiting = mailbox.take(0)
        assert list(waiting) == ['agent', 'status']
        assert json.loads(waiting['status'])['state'] == 'ready'

    def test_a_page_that_goes_away_is_forgotten(self, api, ready):
        stream = Stream(api.port)
        stream.next()
        assert ready.agent.hub.streams == 1
        stream.close()
        # The server finds out when it next has something to send
        for _ in range(100):
            ready.agent._tell_status(ready.status())
            time.sleep(0.02)
            if ready.agent.hub.streams == 0:
                break
        assert ready.agent.hub.streams == 0

    def test_streams_end_when_the_agent_closes(self, stream, ready):
        stream.next()
        ready.agent.hub.close()
        stream.response.read()   # returns: the server ended the stream
