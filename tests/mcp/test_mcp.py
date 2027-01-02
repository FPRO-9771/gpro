"""Tests for /mcp and the sign-in in front of it (web/mcp, web/routes/oauth.py).

Op behaviour is tested in tests/ops. These cover the MCP adapter: signing in
as a GPRO user, the tool list being the allow list, and calls going through
the op funnel as that user.
"""
import base64
import hashlib
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from tests import factories as f
from tests.conftest import person, sign_in
from web.extensions import db
from web.mcp import protocol
from web.mcp.render import compact_schema
from web.models import Part
from web.ops import SOURCE_MCP, all_ops, tool_definitions
from web.ops.mcp_allowlist import MCP_ALLOWED_OPS
from web.mcp import oauth as oauth_service
from web.mcp.oauth import OAuthService

CLAUDE_CALLBACK = 'https://claude.ai/api/mcp/auth_callback'
VERIFIER = 'a-code-verifier-that-only-claude-knows-0123456789'
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).rstrip(b'=').decode()


@pytest.fixture(autouse=True)
def fresh_limits():
    protocol._calls.clear()
    oauth_service._used_codes.clear()


# --- Signing in, as Claude does it ---

def _register(client, redirect_uri=CLAUDE_CALLBACK):
    return client.post('/oauth/register', json={'redirect_uris': [redirect_uri], 'client_name': 'Claude'})


def _authorize(client, client_id, redirect_uri=CLAUDE_CALLBACK, **changes):
    query = {'client_id': client_id, 'redirect_uri': redirect_uri, 'response_type': 'code',
             'code_challenge': CHALLENGE, 'code_challenge_method': 'S256', 'state': 'xyz', **changes}
    return client.get('/oauth/authorize', query_string=query)


def _held_request(page):
    return page.data.decode().split('name="request" value="')[1].split('"')[0]


def _decide(client, client_id, decision='allow', redirect_uri=CLAUDE_CALLBACK):
    """Open the Allow page and answer it; returns (the response, what went back to Claude)."""
    page = _authorize(client, client_id, redirect_uri)
    back = client.post('/oauth/authorize', data={'request': _held_request(page), 'decision': decision})
    return back, parse_qs(urlsplit(back.headers.get('Location', '')).query)


def _redeem(client, client_id, code, verifier=VERIFIER, redirect_uri=CLAUDE_CALLBACK):
    return client.post('/oauth/token', data={
        'grant_type': 'authorization_code', 'code': code, 'client_id': client_id,
        'redirect_uri': redirect_uri, 'code_verifier': verifier})


def _tokens_for(app, user):
    client = app.test_client()
    sign_in(client, user)
    client_id = _register(client).json['client_id']
    _, params = _decide(client, client_id)
    return {'client_id': client_id, **_redeem(client, client_id, params['code'][0]).json}


@pytest.fixture
def tokens(app, mentor):
    return _tokens_for(app, mentor)


@pytest.fixture
def student(add_user):
    return add_user('Sam Student')


def _rpc(app, access_token):
    client = app.test_client()

    def send(method, params=None, message_id=1):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if message_id is not None:
            message['id'] = message_id
        return client.post('/mcp', json=message, headers={'Authorization': f'Bearer {access_token}'})
    return send


def _caller(send):
    def call_tool(name, /, **arguments):
        result = send('tools/call', {'name': name, 'arguments': arguments}).json['result']
        text = result['content'][0]['text']
        return text, result['isError']
    return call_tool


@pytest.fixture
def rpc(app, tokens):
    """Send one MCP message as the mentor; returns the response."""
    return _rpc(app, tokens['access_token'])


@pytest.fixture
def call(rpc):
    """Call a tool as the mentor; returns (its answer, whether it was an error)."""
    return _caller(rpc)


@pytest.fixture
def student_rpc(app, student):
    return _rpc(app, _tokens_for(app, student)['access_token'])


class TestSigningIn:

    def test_without_a_token_mcp_says_where_to_sign_in(self, anon_client):
        resp = anon_client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        assert resp.status_code == 401
        assert resp.headers['WWW-Authenticate'] == \
            'Bearer resource_metadata="http://localhost/.well-known/oauth-protected-resource"'

        resource = anon_client.get('/.well-known/oauth-protected-resource').json
        assert resource['resource'] == 'http://localhost/mcp'
        server = anon_client.get('/.well-known/oauth-authorization-server').json
        assert server['issuer'] == resource['authorization_servers'][0]
        assert server['code_challenge_methods_supported'] == ['S256']
        assert server['registration_endpoint'].endswith('/oauth/register')

    def test_addresses_are_https_behind_cloud_run(self, anon_client):
        resp = anon_client.get('/.well-known/oauth-authorization-server',
                               headers={'X-Forwarded-Proto': 'https', 'Host': 'cnc.example'})
        assert resp.json['token_endpoint'] == 'https://cnc.example/oauth/token'

    def test_a_session_cookie_is_not_a_token(self, client):
        resp = client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})
        assert resp.status_code == 401

    def test_user_signs_in_and_gets_tokens(self, app, tokens, mentor):
        assert tokens['token_type'] == 'Bearer'
        assert OAuthService.user_for_token(tokens['access_token']).id == mentor.id
        # A refresh token is not an access token
        assert OAuthService.user_for_token(tokens['refresh_token']) is None

    def test_someone_signed_out_is_sent_to_sign_in_and_back(self, app, anon_client, mentor):
        client_id = _register(anon_client).json['client_id']
        resp = _authorize(anon_client, client_id)
        assert resp.status_code == 302
        target = urlsplit(resp.headers['Location'])
        assert target.path == '/sign-in'
        back_to = parse_qs(target.query)['next'][0]
        assert back_to.startswith('/oauth/authorize?')

        sign_in(anon_client, mentor)
        page = anon_client.get(back_to)
        assert page.status_code == 200
        assert b'Connect Claude to GPRO?' in page.data and b'Test Mentor' in page.data

    def test_nothing_is_handed_over_until_the_person_allows_it(self, client):
        page = _authorize(client, _register(client).json['client_id'])
        assert page.status_code == 200 and 'Location' not in page.headers

    def test_code_goes_back_to_claude_with_its_state_and_issuer(self, client):
        back, params = _decide(client, _register(client).json['client_id'])
        assert back.headers['Location'].startswith(CLAUDE_CALLBACK + '?')
        assert params['state'] == ['xyz']
        assert params['iss'] == ['http://localhost']
        assert 'code' in params

    def test_cancel_sends_no_code(self, client):
        _, params = _decide(client, _register(client).json['client_id'], decision='cancel')
        assert params['error'] == ['access_denied'] and 'code' not in params

    def test_allowing_needs_someone_signed_in(self, client, anon_client):
        page = _authorize(client, _register(client).json['client_id'])
        back = anon_client.post('/oauth/authorize',
                                data={'request': _held_request(page), 'decision': 'allow'})
        assert back.status_code == 400 and 'Location' not in back.headers

    def test_allowing_needs_the_request_the_page_was_given(self, client):
        back = client.post('/oauth/authorize', data={'request': 'made-up', 'decision': 'allow'})
        assert back.status_code == 400 and 'Location' not in back.headers

    @pytest.mark.parametrize('redirect_uri', [
        'https://chatgpt.com/connector_platform_oauth_redirect', 'http://localhost/callback'])
    def test_chatgpt_and_this_computer_can_register(self, client, redirect_uri):
        resp = _register(client, redirect_uri)
        assert resp.status_code == 201
        assert _authorize(client, resp.json['client_id'], redirect_uri).status_code == 200

    @pytest.mark.parametrize('redirect_uri', [
        'https://evil.example/callback', 'http://claude.ai/api/mcp/auth_callback', 'not a url'])
    def test_nowhere_else_can_register(self, anon_client, redirect_uri):
        resp = _register(anon_client, redirect_uri)
        assert resp.status_code == 400
        assert resp.json['error'] == 'invalid_redirect_uri'

    def test_a_program_on_this_computer_may_pick_its_port(self, client):
        client_id = _register(client, 'http://localhost/callback').json['client_id']
        assert _authorize(client, client_id, 'http://localhost:53124/callback').status_code == 200
        assert _authorize(client, client_id, 'http://localhost:53124/elsewhere').status_code == 400

    def test_authorize_refuses_a_redirect_the_client_did_not_register(self, client):
        client_id = _register(client).json['client_id']
        assert _authorize(client, client_id, 'https://claude.ai/somewhere/else').status_code == 400

    def test_authorize_needs_pkce(self, client):
        resp = _authorize(client, _register(client).json['client_id'], code_challenge='')
        assert parse_qs(urlsplit(resp.headers['Location']).query)['error'] == ['invalid_request']

    def test_a_code_works_once(self, client):
        client_id = _register(client).json['client_id']
        _, params = _decide(client, client_id)
        assert _redeem(client, client_id, params['code'][0]).status_code == 200
        again = _redeem(client, client_id, params['code'][0])
        assert again.status_code == 400 and again.json['error'] == 'invalid_grant'

    def test_a_code_needs_its_verifier_and_its_client(self, client):
        client_id = _register(client).json['client_id']
        _, params = _decide(client, client_id)
        assert _redeem(client, client_id, params['code'][0], verifier='wrong').status_code == 400
        other = _register(client, 'http://localhost/callback').json['client_id']
        assert _redeem(client, other, params['code'][0]).status_code == 400

    def test_refresh_gives_new_tokens(self, app, anon_client, tokens, mentor):
        resp = anon_client.post('/oauth/token', data={
            'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'],
            'client_id': tokens['client_id']})
        assert resp.status_code == 200
        assert resp.headers['Cache-Control'] == 'no-store'
        assert OAuthService.user_for_token(resp.json['access_token']).id == mentor.id

    def test_the_persons_pass_goes_with_each_call(self, app, tokens, mentor, rpc, project, fpro_docs):
        assert OAuthService.caller(tokens['access_token'])[1] == mentor.id      # In tests it is their id
        rpc('tools/call', {'name': 'list_documents', 'arguments': {'project_id': project.id}})
        assert fpro_docs.asked[0][2] == mentor.id

    def test_a_token_from_before_it_had_the_pass_still_works(self, app, mentor):
        old = oauth_service._sign('access', {'person': person(mentor.name, kind='adult', fpro='coach')})
        user, ticket = OAuthService.caller(old)
        assert user.id == mentor.id and ticket is None

    def test_an_access_token_does_not_refresh(self, anon_client, tokens):
        resp = anon_client.post('/oauth/token', data={
            'grant_type': 'refresh_token', 'refresh_token': tokens['access_token'],
            'client_id': tokens['client_id']})
        assert resp.status_code == 400

    def _renew(self, client, tokens):
        return client.post('/oauth/token', data={
            'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'],
            'client_id': tokens['client_id']})

    def test_someone_switched_off_at_fpro_team_cannot_renew(self, anon_client, tokens, fpro, mentor):
        del fpro.people[mentor.id]
        resp = self._renew(anon_client, tokens)
        assert resp.status_code == 400 and resp.json['error'] == 'invalid_grant'

    def test_someone_who_left_the_team_cannot_renew(self, anon_client, tokens, fpro, mentor):
        fpro.people[mentor.id] = {**fpro.people[mentor.id], 'orgs': {}}
        assert self._renew(anon_client, tokens).status_code == 400

    def test_renewing_brings_what_changed_at_fpro_team(self, anon_client, tokens, fpro, mentor):
        assert OAuthService.user_for_token(tokens['access_token']).is_mentor
        fpro.people[mentor.id] = {**fpro.people[mentor.id], 'kind': 'student'}
        renewed = self._renew(anon_client, tokens).json
        assert not OAuthService.user_for_token(renewed['access_token']).is_mentor

    def test_claude_carries_on_while_fpro_team_is_down(self, anon_client, tokens, fpro, mentor):
        fpro.down = True
        renewed = self._renew(anon_client, tokens).json
        assert OAuthService.user_for_token(renewed['access_token']).id == mentor.id

    def test_connecting_while_fpro_team_is_down_says_so(self, client, fpro):
        client_id = _register(client).json['client_id']
        page = _authorize(client, client_id)
        fpro.down = True
        back = client.post('/oauth/authorize', data={'request': _held_request(page), 'decision': 'allow'})
        assert back.status_code == 503 and b'did not answer' in back.data

    def test_tokens_from_before_fpro_team_are_refused_not_broken(self, anon_client, tokens):
        from web.mcp.oauth import _sign
        old = _sign('refresh', {'uid': 1, 'client_id': tokens['client_id']})
        assert self._renew(anon_client, {**tokens, 'refresh_token': old}).status_code == 400
        assert OAuthService.user_for_token(_sign('access', {'uid': 1})) is None

    def test_someone_not_on_a_team_is_told_so_and_not_sent_round_for_ever(self, anon_client):
        sign_in(anon_client, person('Pat Parent', kind='adult'))
        page = _authorize(anon_client, _register(anon_client).json['client_id'])
        assert page.status_code == 403 and b'Switch person' in page.data

    def test_account_page_leads_to_the_shared_steps(self, client):
        assert b'href="https://fpro.team/connect"' in client.get('/account').data


class TestProtocol:

    def test_initialize(self, rpc):
        result = rpc('initialize', {'protocolVersion': '2025-06-18'}).json['result']
        assert result['protocolVersion'] == '2025-06-18'
        assert result['capabilities'] == {'tools': {}}
        assert result['serverInfo']['name'] == 'gpro'
        assert 'inches' in result['instructions']

    def test_initialize_with_an_unknown_version_offers_the_newest(self, rpc):
        result = rpc('initialize', {'protocolVersion': '1999-01-01'}).json['result']
        assert result['protocolVersion'] == protocol.PROTOCOL_VERSIONS[0]

    def test_notification_gets_no_reply(self, rpc):
        resp = rpc('notifications/initialized', message_id=None)
        assert resp.status_code == 202 and resp.data == b''

    def test_ping(self, rpc):
        assert rpc('ping').json['result'] == {}

    def test_unknown_method(self, rpc):
        assert rpc('resources/list').json['error']['code'] == protocol.METHOD_NOT_FOUND

    def test_not_a_message(self, app, tokens):
        resp = app.test_client().post(
            '/mcp', json=[1, 2], headers={'Authorization': f"Bearer {tokens['access_token']}"})
        assert resp.status_code == 400

    def test_instructions_are_not_cut_short(self):
        """Claude Code cuts them at 2,048 characters."""
        assert len(protocol.INSTRUCTIONS) < 2000

    def test_instructions_name_only_tools_that_exist(self):
        import re
        named = set(re.findall(r'\b[a-z]+(?:_[a-z]+)+\b', protocol.INSTRUCTIONS))
        assert named and named <= set(MCP_ALLOWED_OPS)


class TestTools:

    def test_a_mentor_is_offered_exactly_the_allow_list(self, rpc):
        tools = rpc('tools/list').json['result']['tools']
        assert {t['name'] for t in tools} == set(MCP_ALLOWED_OPS)

    def test_everyone_else_is_offered_it_less_the_mentor_ops(self, student_rpc):
        names = {t['name'] for t in student_rpc('tools/list').json['result']['tools']}
        mentor_only = {o.name for o in all_ops() if o.mentor_only}
        assert names == set(MCP_ALLOWED_OPS) - mentor_only
        assert 'create_part' in names and 'list_users' not in names

    def test_a_tool_is_the_op_with_its_schema(self, rpc):
        by_name = {t['name']: t for t in rpc('tools/list').json['result']['tools']}
        ops = {d['name']: d for d in tool_definitions(SOURCE_MCP)}
        tool = by_name['get_part']
        assert tool['description'] == ops['get_part']['description']
        assert tool['inputSchema'] == compact_schema(ops['get_part']['inputSchema'])
        assert tool['annotations'] == {'readOnlyHint': True, 'destructiveHint': False}
        assert by_name['create_part']['annotations']['readOnlyHint'] is False

    def test_no_tool_points_at_one_that_is_not_offered(self, rpc):
        """A description or schema that names an op off the allow list sends Claude
        looking for a tool it doesn't have."""
        import re
        not_offered = {o.name for o in all_ops()} - set(MCP_ALLOWED_OPS)
        for tool in rpc('tools/list').json['result']['tools']:
            text = tool['description'] + json.dumps(tool['inputSchema'])
            named = {name for name in not_offered if re.search(rf'\b{name}\b', text)}
            assert not named, f"{tool['name']} names {sorted(named)}"

    def test_call_runs_the_op(self, call, sample_part):
        part, failed = call('get_part', part_id=sample_part.id)
        assert not failed and 'name: Test Part' in part

    def test_a_write_is_saved(self, call, sample_job):
        _, failed = call('update_job', job_id=sample_job.id,
                         operations=[f.drill(f.single(3.0, 3.0))])
        assert not failed
        assert '"x":3,"y":3' in call('get_job', job_id=sample_job.id)[0]

    def test_a_denied_op_is_not_a_tool(self, rpc, sample_part):
        reply = rpc('tools/call', {'name': 'unlink_onshape_part', 'arguments': {'part_id': sample_part.id}}).json
        assert reply['error']['code'] == protocol.INVALID_PARAMS
        assert db.session.get(Part, sample_part.id) is not None

    @pytest.mark.parametrize('name', sorted({o.name for o in all_ops()} - set(MCP_ALLOWED_OPS)))
    def test_every_op_off_the_allow_list_is_refused(self, rpc, name):
        assert 'error' in rpc('tools/call', {'name': name, 'arguments': {}}).json

    def test_an_unknown_tool_is_refused(self, rpc):
        assert rpc('tools/call', {'name': 'no_such_tool'}).json['error']['code'] == protocol.INVALID_PARAMS

    def test_bad_input_comes_back_as_something_to_correct(self, call):
        text, failed = call('get_part', part_id='p1', extra=True)
        assert failed and 'extra' in text

    def test_a_missing_record_comes_back_as_something_to_correct(self, call):
        text, failed = call('get_part', part_id='nonexistent')
        assert failed and 'not found' in text.lower()

    def test_too_many_calls_in_a_minute_are_refused(self, call, sample_part, monkeypatch):
        monkeypatch.setattr(protocol, 'CALLS_PER_MINUTE', 2)
        assert not call('get_part', part_id=sample_part.id)[1]
        assert not call('get_part', part_id=sample_part.id)[1]
        text, failed = call('get_part', part_id=sample_part.id)
        assert failed and 'Too many calls' in text


class TestPrinters:
    """Claude can help when a printer is in trouble, but can't print or see how to connect to one."""

    @pytest.fixture
    def printer(self, app):
        from web.models import Printer
        from web.extensions import db
        from web.services import print_run_service
        print_run_service.forget()
        db.session.add(Printer(name='Purple', ip_address='10.0.0.9', access_code='SECRET99', serial_number='S1'))
        db.session.commit()
        yield Printer.query.one()
        print_run_service.forget()

    def test_it_sees_what_is_wrong(self, call, printer):
        from web.services.print_helper_service import PrintHelperService
        from web.services.print_run_service import PrintRunService
        text, failed = call('list_printer_status')
        assert not failed and 'trouble: computer' in text
        mac = PrintHelperService.enroll(PrintHelperService.setup_code('Pat'), 'Lab Mac 3')['id']
        PrintRunService.check_in(mac, [], [])
        PrintRunService.check_in(mac, [{
            'printer_id': printer.id, 'state': 'paused', 'problem': 'The nozzle is clogged.',
            'fix': 'Ask a mentor to clean it.', 'code': '0300-8016', 'percent': 20,
            'spools': [{'id': 0, 'name': 'Slot 1: PLA Basic', 'type': 'PLA', 'color': 'FF0000'}]}], [])
        text, _ = call('list_printer_status')
        assert '## Purple' in text and 'problem: The nozzle is clogged.' in text and 'fix: Ask a mentor' in text
        assert 'Slot 1: PLA Basic' in text and 'Lab Mac 3|true' in text

    def test_it_never_sees_an_access_code(self, call, printer):
        for name in ('list_printer_status', 'list_printed_parts'):
            assert 'SECRET99' not in call(name)[0]

    def test_it_only_looks_at_printers_and_never_prints(self, rpc):
        import re
        names = {t['name']: t for t in rpc('tools/list').json['result']['tools']}
        printing = {name for name in names if re.search('print', name)}
        looks = {'list_printer_status', 'list_print_runs', 'list_printed_parts', 'get_printed_part',
                 'list_prints_of_onshape_tab'}
        # Counting the good ones is what a person says afterwards
        assert printing == looks | {'add_printed_parts', 'check_printed_parts', 'count_good_prints'}
        assert all(names[name]['annotations']['readOnlyHint'] for name in looks)

    def test_the_guide_is_there_and_names_what_it_says(self, call):
        text, failed = call('read_guide', name='fixing-printers')
        assert not failed and 'list_printer_status' in text
        # Every kind of trouble GPRO can report is in it
        from typing import get_args
        from web.ops.print_runs import PrinterStatus
        kinds = get_args(get_args(PrinterStatus.model_fields['trouble'].annotation)[0])
        assert kinds and all(f'| `{kind}` |' in text for kind in kinds)
