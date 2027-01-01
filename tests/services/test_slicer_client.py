"""Calling the slicer. The network is stood in for."""
import base64

import pytest
import requests

from web.services.errors import ConflictError, InvalidError
from web.services.slicer_client import SlicerClient


@pytest.fixture
def network(monkeypatch):
    calls, answers = [], []

    def respond(status, data):
        response = requests.Response()
        response.status_code = status
        response._content = data if isinstance(data, bytes) else requests.compat.json.dumps(data).encode()
        return response

    def call(url, **options):
        calls.append((url, options))
        return respond(*answers.pop(0))
    monkeypatch.setattr(requests, 'post', call)
    monkeypatch.setattr(requests, 'get', call)
    return calls, answers


def test_on_google_cloud_it_says_who_is_calling(network, monkeypatch):
    monkeypatch.setenv('SLICER_URL', 'https://slicer.run.app/')
    calls, answers = network
    answers += [(200, b'TOKEN'), (200, {'file': base64.b64encode(b'PK').decode(), 'seconds': 1, 'grams': 2})]
    assert SlicerClient.slice(b'm', 'standard', 'pla', 1, True)['file'] == b'PK'
    (identity, asked), (url, sent) = calls
    assert identity.startswith('http://metadata.google.internal/') and asked['params'] == {
        'audience': 'https://slicer.run.app'}
    assert url == 'https://slicer.run.app/slice' and sent['headers'] == {'Authorization': 'Bearer TOKEN'}


def test_a_reason_is_passed_on_and_a_breakdown_is_not(network, monkeypatch):
    monkeypatch.setenv('SLICER_URL', 'http://localhost:8099')
    calls, answers = network
    answers += [(422, {'error': 'It does not fit.'}), (500, {'error': 'x'}), (200, b'<html>')]
    with pytest.raises(InvalidError, match='does not fit'):
        SlicerClient.slice(b'm', 'standard', 'pla', 1, True)
    for _ in range(2):
        with pytest.raises(ConflictError, match='did not answer'):
            SlicerClient.slice(b'm', 'standard', 'pla', 1, True)
    assert calls[0][1]['headers'] == {}


def test_a_step_file_is_converted(network, monkeypatch):
    monkeypatch.setenv('SLICER_URL', 'http://localhost:8099')
    calls, answers = network
    answers += [(200, {'file': base64.b64encode(b'stl').decode()}), (422, {'error': 'It is empty.'})]
    assert SlicerClient.convert(b'step') == b'stl'
    assert calls[0][0] == 'http://localhost:8099/convert'
    assert calls[0][1]['json'] == {'model': base64.b64encode(b'step').decode()}
    with pytest.raises(InvalidError, match='empty'):
        SlicerClient.convert(b'step')
