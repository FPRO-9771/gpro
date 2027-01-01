"""Tests for who may use GPRO: signing in at fpro.team, the gates, and mentors."""
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.conftest import person, sign_in
from web.auth import user_from


class TestSignedOut:

    @pytest.mark.parametrize('path', ['/', '/settings/', '/settings/tools', '/settings/onshape',
                                      '/account', '/parts/anything'])
    def test_pages_send_you_to_sign_in(self, anon_client, path):
        response = anon_client.get(path)

        assert response.status_code == 302
        assert urlsplit(response.headers['Location']).path == '/sign-in'

    def test_signing_in_remembers_where_you_were_going(self, anon_client):
        location = anon_client.get('/settings/tools?x=1').headers['Location']

        assert parse_qs(urlsplit(location).query)['next'] == ['/settings/tools?x=1']

    def test_a_form_post_is_not_replayed_after_signing_in(self, anon_client):
        location = anon_client.post('/settings/seasons/create', data={'name': '2030'}).headers['Location']

        assert urlsplit(location).path == '/sign-in'
        assert 'next' not in parse_qs(urlsplit(location).query)

    def test_an_old_bookmark_of_the_login_page_works(self, anon_client):
        assert anon_client.get('/login').headers['Location'] == '/sign-in'

    def test_every_route_but_signing_in_needs_a_user(self, app, anon_client):
        parent = app.test_client()
        sign_in(parent, person('Pat Parent', kind='adult'))
        open_to_all = {'auth.login', 'fpro_sign_in.sign_in', 'fpro_sign_in.sign_in_return',
                       'fpro_sign_in.sign_out', 'static'}
        # How an AI app signs someone in (tests/mcp): /oauth/authorize sends a
        # signed-out person to sign in, and /mcp itself answers 401
        open_to_all |= {'oauth.protected_resource', 'oauth.authorization_server', 'oauth.register',
                        'oauth.authorize', 'oauth.decide', 'oauth.token'}
        # The team's guides, for anyone to read (tests/routes/test_guides.py)
        open_to_all |= {'guides.index', 'guides.index_markdown', 'guides.guide', 'guides.guide_markdown'}
        # What a new Mac runs to be set up. It holds no secrets: that takes a mentor's code
        # (tests/services/test_print_run_service.py)
        open_to_all |= {'helper.script'}
        # Where Claude sends a model's file. The address itself is signed, for one part and a few
        # minutes (tests/routes/test_print_a_file.py)
        open_to_all |= {'prints.upload'}
        for rule in app.url_map.iter_rules():
            if rule.endpoint in open_to_all:
                continue
            path = rule.rule
            for argument in rule.arguments:
                path = path.replace(f'<{argument}>', '1').replace(f'<int:{argument}>', '1')
            method = 'GET' if 'GET' in rule.methods else 'POST'
            response = anon_client.open(path, method=method)
            assert response.status_code in (302, 401), f'{rule.endpoint} is open to anyone'
            if response.status_code == 302:
                assert urlsplit(response.headers['Location']).path == '/sign-in', rule.endpoint
            # Being on fpro.team's list is not enough
            assert parent.open(path, method=method).status_code in (401, 403), rule.endpoint


class TestSigningIn:

    def go(self, client, path='/settings/tools', who='sam', **more):
        """Open a page, and come back from fpro.team as ``who``. Returns what fpro.team was
        sent, and the answer to coming back."""
        to_sign_in = client.get(path, **more).headers['Location']
        to_fpro = urlsplit(client.get(to_sign_in, **more).headers['Location'])
        asked = {name: values[0] for name, values in parse_qs(to_fpro.query).items()}
        return to_fpro, asked, client.get('/sign-in/return', query_string={
            'code': who, 'state': asked['state']}, **more)

    def test_there_and_back(self, anon_client, add_user):
        add_user('Sam')
        to_fpro, asked, back = self.go(anon_client)

        assert (to_fpro.netloc, to_fpro.path) == ('fpro.team', '/sso/authorize')
        assert asked['redirect_uri'] == 'http://localhost/sign-in/return'
        assert back.headers['Location'] == '/settings/tools'
        assert 'Sam' in anon_client.get('/settings/tools').get_data(as_text=True)

    def test_the_way_back_is_https_behind_cloud_run(self, anon_client):
        _, asked, _ = self.go(anon_client, headers={'X-Forwarded-Proto': 'https'},
                              base_url='http://cnc.fpro.team')

        assert asked['redirect_uri'] == 'https://cnc.fpro.team/sign-in/return'

    def test_signing_in_while_another_tab_checks_the_printers(self, client):
        """The check must not save the session again: it would undo the sign-in."""
        checked = client.post('/api/ops/list_printer_status', json={})

        assert checked.status_code == 200 and 'Set-Cookie' not in checked.headers

    def test_signing_in_ends_a_session_that_outlives_the_browser(self, anon_client, add_user):
        """Sessions from before 2027 did, and every page saved them again."""
        add_user('Sam')
        with anon_client.session_transaction() as session:
            session.permanent = True
        self.go(anon_client)

        assert 'Set-Cookie' not in anon_client.get('/settings/tools').headers

    def test_no_answer_from_fpro_team_is_said_plainly(self, anon_client, fpro):
        fpro.down = True
        back = self.go(anon_client)[2]

        assert back.status_code == 503 and 'Try again' in back.get_data(as_text=True)

    def test_switching_person_signs_out_here_and_there(self, client):
        assert 'Not you? Switch person' in client.get('/').get_data(as_text=True)

        assert client.get('/sign-out').headers['Location'].startswith('https://fpro.team/sso/sign-out?')
        assert client.get('/').status_code == 302


class TestWhoMayDoWhat:

    @pytest.mark.parametrize('someone, may_use, is_mentor', [
        (person('A student on the team', fpro='member'), True, False),
        (person('A student on the younger team', fproto='member'), True, False),
        (person('A student who mentors the younger team', fpro='member', fproto='mentor'), True, False),
        (person('A student who is an admin', admin=True, fpro='member'), True, True),
        (person('An adult mentor', kind='adult', fpro='mentor'), True, True),
        (person('A coach of the younger team', kind='adult', fproto='coach'), True, True),
        (person('An admin on no team', kind='adult', admin=True), True, True),
        (person('A parent', kind='adult'), False, False),
        (person('A donor', kind='adult', fpro='donor'), False, False),
    ], ids=lambda value: value['name'] if isinstance(value, dict) else '')
    def test_it_comes_from_what_they_are_on_the_team(self, someone, may_use, is_mentor):
        user = user_from(someone)

        assert bool(user) == may_use
        assert bool(user and user.is_mentor) == is_mentor

    def test_someone_who_may_not_is_told_why(self, anon_client):
        sign_in(anon_client, person('Pat Parent', kind='adult'))
        page = anon_client.get('/')

        assert page.status_code == 403
        assert 'Hi Pat Parent' in page.get_data(as_text=True) and 'Ask a coach' in page.get_data(as_text=True)
        assert anon_client.get('/api/ops').status_code == 403
        assert anon_client.get('/guides/').status_code == 200

    def test_a_student_does_not_get_the_mentors_pages(self, anon_client, add_user):
        sign_in(anon_client, add_user('Sam'))

        assert anon_client.get('/settings/printers').headers['Location'] == '/'


def test_account_page_points_to_fpro_team(client):
    page = client.get('/account').get_data(as_text=True)

    assert 'Test Mentor' in page and 'https://fpro.team' in page and 'assword' not in page
