"""Parts to be 3D printed, from Onshape's model to the print file. Onshape and the slicer are
stood in for."""
import pytest

from scripts.try_slicer import cube
from web.models import PrintedPart
from web.ops import SOURCE_MCP, SOURCE_WEB, OpConflict, OpInvalid, all_ops, is_allowed, run_op
from web.ops.core import OpContext
from web.services import print_service
from web.services.errors import InvalidError
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.print_service import PrintService, model_size
from web.services.slicer_client import SlicerClient

WEB = OpContext(source=SOURCE_WEB, actor='Sam', mentor=True)


@pytest.fixture
def onshape(app, season, tmp_path, monkeypatch):
    """One part in the library. ``model`` is what Onshape sends; ``asked`` is what it was asked."""
    monkeypatch.setenv('PRINT_FILES_DIR', str(tmp_path / 'prints'))
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    OnshapeLibrary._save('tree.json', {
        'refreshed_at': 'today', 'hidden': [], 'folders': {}, 'documents': {
            'd': {'name': 'Robot', 'parent': None, 'workspace_id': 'w', 'modified_at': None}}})
    OnshapeLibrary._save('document-d.json', {'loaded_at': 'today', 'parts': [{
        'id': 'e.J/D', 'document': 'Robot', 'document_id': 'd', 'workspace_id': 'w',
        'element_id': 'e', 'part_id': 'J/D', 'studio': 'Bracket', 'name': 'Part 1',
        'material': None}]})

    class Onshape:
        model, asked = cube(), []
    onshape = Onshape()
    onshape.asked = []

    def get(url, params=None, **options):
        onshape.asked.append((url, params))
        return onshape.model
    monkeypatch.setattr(OnshapeClient, 'get', staticmethod(get))
    return onshape


@pytest.fixture
def slicer(monkeypatch):
    asked = []

    def slice(model, **choices):
        asked.append((model, choices))
        return {'file': b'PK print file', 'seconds': 1440, 'grams': 6.4}
    monkeypatch.setattr(SlicerClient, 'slice', staticmethod(slice))
    return asked


def add(**fields):
    return run_op('add_printed_part', {
        'onshape_id': 'e.J/D', 'name': 'Motor Bracket', 'category': 'Shooter', **fields}, WEB)


def test_the_model_comes_from_onshape_in_millimeters(onshape):
    part = add()
    url, params = onshape.asked[0]
    assert url == '/parts/d/d/w/w/e/e/partid/J%2FD/stl'
    assert (params['units'], params['mode']) == ('millimeter', 'binary')
    assert part.size == pytest.approx([1, 1, 1], abs=.001)      # a 1 inch cube
    assert (part.category.name, part.added_by, part.too_big) == ('Shooter', 'Sam', False)
    assert [p.id for p in run_op('list_printed_parts', {}, WEB).parts] == [part.id]
    assert [p.id for p in run_op('list_prints_of_onshape_part', {'onshape_id': 'e.J/D'}, WEB).parts
            ] == [part.id]


@pytest.mark.parametrize('model', [b'', b'solid x', b'\0' * 84, cube()[:-1]])
def test_something_that_is_not_a_model_is_refused(onshape, model):
    onshape.model = model
    with pytest.raises(OpInvalid):
        add()
    assert PrintedPart.query.count() == 0


def test_a_model_with_no_numbers_in_it_is_refused():
    broken = bytearray(cube())
    broken[96:100] = b'\xff\xff\xff\x7f'
    with pytest.raises(InvalidError):
        model_size(bytes(broken))


def test_the_same_print_is_only_sliced_once(onshape, slicer):
    part = add()
    ready = run_op('prepare_print', {'id': part.id}, WEB)
    assert (ready.seconds, ready.grams) == (1440, 6.4)
    file = run_op('download_print_file', {'id': part.id}, WEB)
    assert (file.filename, file.content) == ('Motor_Bracket_pla_standard.gcode.3mf', b'PK print file')
    assert slicer == [(cube(), {'strength': 'standard', 'filament': 'pla', 'copies': 1, 'orient': True})]
    assert run_op('download_print_file', {'id': part.id, 'copies': 2}, WEB).filename.endswith('_x2.gcode.3mf')
    assert len(slicer) == 2 and len(onshape.asked) == 1


def test_a_changed_model_or_preset_is_sliced_again(onshape, slicer, monkeypatch):
    part = add()
    run_op('prepare_print', {'id': part.id}, WEB)
    onshape.model = cube(50.8)
    assert run_op('refresh_printed_part', {'id': part.id}, WEB).size == pytest.approx([2, 2, 2], abs=.001)
    run_op('prepare_print', {'id': part.id}, WEB)
    assert slicer[-1][0] == cube(50.8)
    presets = print_service.slicing.presets()
    presets['printer']['bed'] = 'Another'
    monkeypatch.setattr(print_service.slicing, 'presets', lambda: presets)
    run_op('prepare_print', {'id': part.id}, WEB)
    assert len(slicer) == 3


def test_a_part_too_big_for_the_printer(onshape, slicer):
    onshape.model = cube(300)
    part = add()
    assert part.too_big
    with pytest.raises(OpInvalid, match='too big'):
        run_op('prepare_print', {'id': part.id}, WEB)
    assert not slicer
    assert not PrintService.too_big([256, 10, 256])


def test_no_slicer_says_so(onshape, monkeypatch):
    monkeypatch.delenv('SLICER_URL', raising=False)
    with pytest.raises(OpConflict, match='no slicer'):
        run_op('prepare_print', {'id': add().id}, WEB)


def test_ai_cannot_print():
    ours = [op.name for op in all_ops() if op.handler.__module__ == 'web.ops.printing']
    assert len(ours) == 9 and not any(is_allowed(name, SOURCE_MCP) for name in ours)


def test_pages(onshape, slicer, client):
    client.post('/prints/add', data={'onshape_id': 'e.J/D', 'name': 'Motor Bracket', 'category': 'Shooter'})
    part = PrintedPart.query.one()
    html = client.get(f'/prints/{part.id}').get_data(as_text=True)
    assert 'Motor Bracket' in html and 'PETG' in html and '1.00"' in html
    for page in ('/', '/search?q=motor'):
        assert f'/prints/{part.id}' in client.get(page).get_data(as_text=True)
    assert f'/prints/{part.id}' not in client.get('/search?q=wheel').get_data(as_text=True)
    assert client.get(f'/api/ops/download_print_file?id={part.id}').data == b'PK print file'
    assert client.get('/prints/none').status_code == 404
    client.post(f'/prints/{part.id}/delete')
    assert PrintedPart.query.count() == 0


def test_signed_out(onshape, anon_client):
    id = add().id
    assert anon_client.get(f'/prints/{id}').status_code == 302
    assert anon_client.get(f'/api/ops/download_print_file?id={id}').status_code != 200
