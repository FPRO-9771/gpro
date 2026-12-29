"""Tests for signing in: the login page, passwords, Google, and the Users pages."""
from urllib.parse import parse_qs, urlsplit

import pytest

from tests.conftest import sign_in
from web.models import User
from web.services import user_service
from web.services.google_service import GoogleService
from web.services.user_service import UserService

PASSWORD = 'correct-horse'


@pytest.fixture
def pat(app):
    """A user who signs in with a username and password."""
    return UserService.create('Pat', username='pat', password=PASSWORD)


def log_in(client, username='pat', password=PASSWORD, next_url=None):
    query = {'next': next_url} if next_url else None
    return client.post('/login', query_string=query,
                       data={'username': username, 'password': password})


class TestSignedOut:

    @pytest.mark.parametrize('path', ['/', '/settings/', '/settings/tools', '/settings/users',
                                      '/account', '/parts/anything'])
    def test_pages_send_you_to_the_login_page(self, anon_client, path):
        response = anon_client.get(path)

        assert response.status_code == 302
        assert urlsplit(response.headers['Location']).path == '/login'

    def test_the_login_page_remembers_where_you_were_going(self, anon_client):
        location = anon_client.get('/settings/tools?x=1').headers['Location']

        assert parse_qs(urlsplit(location).query)['next'] == ['/settings/tools?x=1']

    def test_a_form_post_is_not_replayed_after_signing_in(self, anon_client):
        location = anon_client.post('/settings/seasons/create', data={'name': '2030'}).headers['Location']

        assert urlsplit(location).path == '/login'
        assert 'next' not in parse_qs(urlsplit(location).query)

    def test_every_route_but_signing_in_needs_a_user(self, app, anon_client):
        open_to_all = {'auth.login', 'auth.google', 'auth.google_callback', 'auth.logout', 'static'}
        # How an AI app signs someone in (tests/mcp): /oauth/authorize sends a
        # signed-out person to the login page, and /mcp itself answers 401
        open_to_all |= {'oauth.protected_resource', 'oauth.authorization_server', 'oauth.register',
                        'oauth.authorize', 'oauth.decide', 'oauth.token'}
        # The team's guides, for anyone to read (tests/routes/test_guides.py)
        open_to_all |= {'guides.index', 'guides.index_markdown', 'guides.guide', 'guides.guide_markdown'}
        # What a new Mac runs to be set up. It holds no secrets: that takes a mentor's code
        # (tests/services/test_print_run_service.py)
        open_to_all |= {'helper.script'}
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
                assert urlsplit(response.headers['Location']).path == '/login', rule.endpoint


class TestPasswordSignIn:

    def test_login_page(self, anon_client):
        page = anon_client.get('/login').get_data(as_text=True)

        assert 'name="username"' in page and 'name="password"' in page
        assert 'Sign in with Google' not in page          # no Google client in tests

    def test_right_password_signs_in(self, anon_client, pat):
        response = log_in(anon_client)

        assert response.status_code == 302
        assert urlsplit(response.headers['Location']).path == '/'
        assert 'Pat' in anon_client.get('/').get_data(as_text=True)

    def test_username_ignores_case_and_spaces(self, anon_client, pat):
        assert log_in(anon_client, username='  PAT ').status_code == 302

    def test_wrong_password_stays_on_the_login_page(self, anon_client, pat):
        response = log_in(anon_client, password='wrong-password')

        assert response.status_code == 200
        assert 'do not match' in response.get_data(as_text=True)
        assert anon_client.get('/').status_code == 302

    def test_unknown_username_gets_the_same_answer(self, anon_client, pat):
        assert 'do not match' in log_in(anon_client, username='nobody').get_data(as_text=True)

    def test_a_google_user_has_no_password_to_guess(self, anon_client, add_user):
        add_user('Gil', email='gil@example.com')

        assert log_in(anon_client, username='gil@example.com', password='').status_code == 200

    def test_goes_on_to_the_page_asked_for(self, anon_client, pat):
        response = log_in(anon_client, next_url='/settings/tools')

        assert response.headers['Location'] == '/settings/tools'

    @pytest.mark.parametrize('elsewhere', [
        'https://evil.example/', '//evil.example/', '/\\evil.example', 'evil.example', 'javascript:alert(1)'])
    def test_never_goes_on_to_another_site(self, anon_client, pat, elsewhere):
        response = log_in(anon_client, next_url=elsewhere)

        assert response.headers['Location'] == '/'

    def test_too_many_wrong_passwords_lock_the_username_for_a_while(self, anon_client, pat, monkeypatch):
        for _ in range(user_service.MAX_FAILURES):
            log_in(anon_client, password='wrong-password')

        locked = log_in(anon_client)                      # even the right one, now
        assert locked.status_code == 200
        assert 'Too many wrong passwords' in locked.get_data(as_text=True)

        later = user_service.time.time() + user_service.LOCK_SECONDS + 1
        monkeypatch.setattr(user_service.time, 'time', lambda: later)
        assert log_in(anon_client).status_code == 302

    def test_a_right_password_forgets_earlier_wrong_ones(self, anon_client, pat):
        for _ in range(user_service.MAX_FAILURES - 1):
            log_in(anon_client, password='wrong-password')
        assert log_in(anon_client).status_code == 302
        anon_client.get('/logout')

        log_in(anon_client, password='wrong-password')
        assert log_in(anon_client).status_code == 302

    def test_logout(self, client):
        response = client.get('/logout')

        assert urlsplit(response.headers['Location']).path == '/login'
        assert client.get('/').status_code == 302

    def test_signed_in_user_skips_the_login_page(self, client):
        assert client.get('/login').headers['Location'] == '/'


@pytest.fixture
def google(app, monkeypatch):
    """Google sign-in switched on, with Google itself replaced: set
    ``google['profile']`` to whoever "signs in"."""
    app.config.update(GOOGLE_CLIENT_ID='client-id', GOOGLE_CLIENT_SECRET='client-secret')
    answer = {'profile': None, 'calls': []}

    def profile(code, callback_url):
        answer['calls'].append((code, callback_url))
        return answer['profile']

    monkeypatch.setattr(GoogleService, 'profile', staticmethod(profile))
    return answer


def start_google(client, next_url=None):
    """Go to Google; returns the state value it was sent."""
    response = client.get('/login/google', query_string={'next': next_url} if next_url else None)
    location = urlsplit(response.headers['Location'])
    assert location.netloc == 'accounts.google.com'
    query = parse_qs(location.query)
    assert query['client_id'] == ['client-id']
    assert query['redirect_uri'] == ['http://localhost/login/google/callback']
    assert query['prompt'] == ['select_account']
    return query['state'][0]


def finish_google(client, state, code='a-code'):
    return client.get('/login/google/callback', query_string={'state': state, 'code': code})


class TestGoogleSignIn:

    def test_login_page_offers_google_when_it_is_set_up(self, anon_client, google):
        assert 'Sign in with Google' in anon_client.get('/login').get_data(as_text=True)

    def test_without_a_google_client_the_button_goes_nowhere(self, anon_client):
        response = anon_client.get('/login/google')

        assert urlsplit(response.headers['Location']).path == '/login'

    def test_a_listed_address_signs_in(self, anon_client, google, add_user):
        add_user('Sam', email='sam@school.example')
        google['profile'] = {'email': 'Sam@School.example', 'name': 'Samuel'}

        response = finish_google(anon_client, start_google(anon_client, '/settings/tools'))

        assert response.headers['Location'] == '/settings/tools'
        assert google['calls'] == [('a-code', 'http://localhost/login/google/callback')]
        assert 'Sam' in anon_client.get('/').get_data(as_text=True)

    def test_an_unlisted_address_is_turned_away_and_not_added(self, anon_client, google):
        google['profile'] = {'email': 'stranger@example.com', 'name': 'Stranger'}

        response = finish_google(anon_client, start_google(anon_client), )

        assert urlsplit(response.headers['Location']).path == '/login'
        page = anon_client.get('/login').get_data(as_text=True)
        assert 'stranger@example.com is not on GPRO' in page
        assert User.query.count() == 0
        assert anon_client.get('/').status_code == 302

    def test_a_mentor_signs_in_as_a_mentor(self, anon_client, google, mentor):
        google['profile'] = {'email': mentor.email, 'name': 'Whatever Google Says'}

        finish_google(anon_client, start_google(anon_client))

        assert anon_client.get('/settings/users').status_code == 200
        assert mentor.name == 'Test Mentor'

    def test_an_answer_nobody_asked_for_is_refused(self, anon_client, google, add_user):
        add_user('Sam', email='sam@school.example')
        google['profile'] = {'email': 'sam@school.example', 'name': 'Sam'}

        assert urlsplit(finish_google(anon_client, 'made-up').headers['Location']).path == '/login'

        start_google(anon_client)
        assert urlsplit(finish_google(anon_client, 'made-up').headers['Location']).path == '/login'
        assert google['calls'] == []
        assert anon_client.get('/').status_code == 302

    def test_a_state_works_once(self, anon_client, google, add_user):
        add_user('Sam', email='sam@school.example')
        google['profile'] = {'email': 'sam@school.example', 'name': 'Sam'}
        state = start_google(anon_client)
        finish_google(anon_client, state)
        anon_client.get('/logout')

        assert urlsplit(finish_google(anon_client, state).headers['Location']).path == '/login'
        assert anon_client.get('/').status_code == 302

    def test_cancelling_at_google_or_an_unconfirmed_account(self, anon_client, google):
        state = start_google(anon_client)
        response = anon_client.get('/login/google/callback',
                                   query_string={'state': state, 'error': 'access_denied'})
        assert urlsplit(response.headers['Location']).path == '/login'

        google['profile'] = None
        finish_google(anon_client, start_google(anon_client))
        assert anon_client.get('/').status_code == 302

    def test_callback_address_is_https_behind_cloud_run(self, anon_client, google):
        response = anon_client.get('/login/google', headers={'X-Forwarded-Proto': 'https'},
                                   base_url='http://cnc.fpro.team')
        query = parse_qs(urlsplit(response.headers['Location']).query)

        assert query['redirect_uri'] == ['https://cnc.fpro.team/login/google/callback']


class TestGoogleProfile:
    """What GoogleService.profile makes of Google's answers."""

    class Answer:
        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    @pytest.fixture
    def answers(self, app, monkeypatch):
        app.config.update(GOOGLE_CLIENT_ID='client-id', GOOGLE_CLIENT_SECRET='client-secret')
        from web.services import google_service
        answers = {'token': {'access_token': 't'}, 'info': {}}
        monkeypatch.setattr(google_service.requests, 'post',
                            lambda *a, **k: self.Answer(answers['token']))
        monkeypatch.setattr(google_service.requests, 'get',
                            lambda *a, **k: self.Answer(answers['info']))
        return answers

    def test_verified_email(self, answers):
        answers['info'] = {'email': 'sam@school.example', 'email_verified': True, 'name': 'Sam'}
        assert GoogleService.profile('code', 'cb') == {'email': 'sam@school.example', 'name': 'Sam'}

    def test_unverified_email_is_nobody(self, answers):
        answers['info'] = {'email': 'sam@school.example', 'email_verified': False, 'name': 'Sam'}
        assert GoogleService.profile('code', 'cb') is None

    def test_refused_code_is_nobody(self, answers):
        answers['token'] = {'error': 'invalid_grant'}
        assert GoogleService.profile('code', 'cb') is None


class TestUsersPage:

    def test_lists_users(self, client, mentor, pat):
        page = client.get('/settings/users').get_data(as_text=True)

        assert 'mentor@example.com' in page and 'pat' in page and '(you)' in page

    def test_only_mentors_see_it(self, app, pat):
        client = app.test_client()
        sign_in(client, pat)

        assert client.get('/settings/users').headers['Location'] == '/'
        assert client.post('/settings/users/create', data={'name': 'X', 'email': 'x@example.com'}
                           ).headers['Location'] == '/'
        assert UserService.find_by_email('x@example.com') is None
        assert 'Manage Users' not in client.get('/settings/').get_data(as_text=True)

    def test_add_a_google_user(self, client):
        client.post('/settings/users/create',
                    data={'name': 'Sam', 'email': ' Sam@School.example ', 'is_mentor': 'on'})

        user = UserService.find_by_email('sam@school.example')
        assert (user.name, user.is_mentor, user.has_password) == ('Sam', True, False)

    def test_add_a_password_user_who_can_then_sign_in(self, app, client):
        client.post('/settings/users/create',
                    data={'name': 'Pat', 'username': 'Pat', 'password': PASSWORD})

        assert UserService.find_by_username('pat').is_mentor is False
        assert log_in(app.test_client()).status_code == 302

    def test_set_a_forgotten_password(self, app, client, pat):
        client.post(f'/settings/users/{pat.id}/password', data={'password': 'a-new-password'})

        other = app.test_client()
        assert log_in(other).status_code == 200
        assert log_in(other, password='a-new-password').status_code == 302

    def test_make_and_unmake_a_mentor(self, client, pat):
        client.post(f'/settings/users/{pat.id}/mentor', data={'is_mentor': 'yes'})
        assert pat.is_mentor is True

        client.post(f'/settings/users/{pat.id}/mentor', data={'is_mentor': 'no'})
        assert pat.is_mentor is False

    def test_remove_a_user(self, client, pat):
        client.post(f'/settings/users/{pat.id}/delete')

        assert UserService.find_by_username('pat') is None


class TestAccountPage:

    def test_password_user_can_change_their_password(self, app, pat):
        client = app.test_client()
        log_in(client)

        assert 'Change Password' in client.get('/account').get_data(as_text=True)
        client.post('/account/password',
                    data={'current_password': PASSWORD, 'new_password': 'another-password'})

        assert log_in(app.test_client(), password='another-password').status_code == 302

    def test_google_user_has_no_password_form(self, client):
        page = client.get('/account').get_data(as_text=True)

        assert 'mentor@example.com' in page and 'Change Password' not in page
