"""What is sent to Onshape, with Onshape stood in for."""
import pytest

from onshape_export import sender
from tests.onshape_export.parts import cuts, export, outline
from web.services.errors import ConflictError, InvalidError

DOCUMENT = f'https://cad.onshape.com/documents/{"a" * 24}/w/{"b" * 24}'


@pytest.fixture
def onshape(monkeypatch):
    calls = []

    def call(method, path, body=None):
        calls.append((method, path, body))
        if path.endswith('/features'):
            return {'feature': {'featureId': f'F{len(calls)}'}, 'sourceMicroversion': f'state{len(calls)}',
                    'featureState': {'featureStatus': onshape_status.get(len(calls), 'OK')}}
        return {'id': 'e' * 24}
    onshape_status = {}
    monkeypatch.setattr(sender, 'call', call)
    call.calls, call.status = calls, onshape_status
    return call


def test_a_tab_is_made_and_the_sketch_id_filled_in(onshape):
    tab = sender.create_tab(sender.Tab.from_url(DOCUMENT + f'/e/{"c" * 24}?x=1'), 'Plate')
    assert tab.url == f'{DOCUMENT}/e/{"e" * 24}'
    assert sender.send_features(tab, export(cuts(outline())).features) == 'state3'
    assert onshape.calls[0][2] == {'name': 'Plate'}
    assert '"F2"' in __import__('json').dumps(onshape.calls[2][2])


def test_it_stops_at_a_feature_onshape_cannot_build(onshape):
    onshape.status[1] = 'ERROR'
    with pytest.raises(ConflictError, match='Plate sketch'):
        sender.send_features(sender.Tab('d', 'w', 'e'), export(cuts(outline())).features)
    assert len(onshape.calls) == 1


@pytest.mark.parametrize('url', ['', 'https://example.com/documents/x', 'http://cad.onshape.com/documents/',
                                 f'https://cad.onshape.com.example.com/documents/{"a" * 24}/w/{"b" * 24}'])
def test_other_links_are_refused(url):
    with pytest.raises(InvalidError):
        sender.Tab.from_url(url)
