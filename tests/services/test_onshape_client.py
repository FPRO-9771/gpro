"""The one place that talks to Onshape: signing, redirects, and writing calls down. The network is stood in for."""
import requests
import pytest

from web.models import OnshapeCall
from web.services.errors import ConflictError, InvalidError
from web.services.onshape_client import OnshapeClient, signature


@pytest.fixture
def network(app, monkeypatch):
    """Answers each request with the next of ``answers``: (status, location or body)."""
    monkeypatch.setenv('ONSHAPE_ACCESS_KEY', 'ACCESS')
    monkeypatch.setenv('ONSHAPE_SECRET_KEY', 'SECRET')

    class Network:
        sent, answers = [], []

    network = Network()
    network.sent, network.answers = [], []

    def send(self, request, **options):
        assert options['allow_redirects'] is False
        network.sent.append((request.method, request.url, dict(request.headers), request.body))
        response = requests.Response()
        response.status_code, what = network.answers.pop(0)
        if response.is_redirect or 300 <= response.status_code < 400:
            response.headers['Location'] = what
        else:
            response._content = what
        return response
    monkeypatch.setattr(requests.Session, 'send', send)
    return network


def test_the_signature_follows_onshapes_recipe():
    # Worked out with: printf '...' | openssl dgst -sha256 -hmac SECRET -binary | base64
    assert signature('GET', 'https://cad.onshape.com/api/documents?a=1&B=2', 'Nonce0123456789AB',
                     'Mon, 11 Apr 2016 20:08:56 GMT', 'application/json', 'ACCESS', 'SECRET'
                     ) == 'On ACCESS:HmacSHA256:jbt5wiXJGqz6nvJzWuNBh9yg4O7wV8gFGOUjyurUaww='


def test_requests_are_signed_and_the_secret_is_never_sent(network):
    network.answers = [(200, b'{"id": 1}'), (200, b'{}')]
    assert OnshapeClient.request('POST', '/documents', body={'name': 'x'}).json() == {'id': 1}
    OnshapeClient.get('/documents', {'q': 'a b'})
    (method, url, headers, body), (_, second, others, _) = network.sent
    assert (method, url, body) == ('POST', 'https://cad.onshape.com/api/v17/documents', b'{"name": "x"}')
    assert headers['Authorization'] == signature(
        method, url, headers['On-Nonce'], headers['Date'], headers['Content-Type'], 'ACCESS', 'SECRET')
    assert second.endswith('?q=a+b') and others['On-Nonce'] != headers['On-Nonce']
    assert 'SECRET' not in str(network.sent)


def test_a_redirect_is_signed_again_but_only_for_onshape(network):
    network.answers = [(307, 'https://cad-usw2.onshape.com/api/x?y=1'), (307, 'https://elsewhere.com/file'), (200, b'ok')]
    assert OnshapeClient.get('/thumbnails/1') == b'ok'
    first, second, third = (headers for _, _, headers, _ in network.sent)
    assert second['Authorization'] == signature(
        'GET', 'https://cad-usw2.onshape.com/api/x?y=1', second['On-Nonce'], second['Date'],
        'application/json', 'ACCESS', 'SECRET')
    assert 'Authorization' not in third
    assert OnshapeCall.query.count() == 2       # what another site answers isn't Onshape's call


def test_redirects_that_never_end_or_are_not_secure_are_refused(network):
    network.answers = [(307, 'https://cad.onshape.com/api/x')] * 6
    with pytest.raises(ConflictError, match='somewhere else'):
        OnshapeClient.get('/x')
    network.answers = [(307, 'http://cad.onshape.com/api/x')]
    with pytest.raises(ConflictError, match='not secure'):
        OnshapeClient.get('/x')


def test_a_refusal_is_written_down_but_not_counted(network):
    network.answers = [(402, b'')]
    with pytest.raises(ConflictError, match='used up'):
        OnshapeClient.get('/x')
    call = OnshapeCall.query.one()
    assert (call.path, call.status, call.counted) == ('/api/v17/x', 402, False)


def test_only_onshape_is_ever_called(network):
    with pytest.raises(InvalidError):
        OnshapeClient.get('https://cad.onshape.com.example.com/api/x')
    assert network.sent == []
