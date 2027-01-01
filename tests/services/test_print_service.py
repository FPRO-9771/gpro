"""Parts to be 3D printed, from Onshape's model to the print file. Onshape and the slicer are
stood in for."""
import io
import json
import zipfile

import pytest

from scripts.try_slicer import cube
from web.extensions import db
from web.mcp.render import render
from web.models import PrintedPart, Project
from web.ops import SOURCE_MCP, SOURCE_WEB, OpConflict, OpInvalid, OpNotFound, all_ops, is_allowed, run_op
from web.ops.core import OpContext
from web.services import print_service
from web.services.errors import InvalidError
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.print_service import PrintService, model_size
from web.services.slicer_client import SlicerClient

WEB = OpContext(source=SOURCE_WEB, actor='Sam', mentor=True)


@pytest.fixture
def onshape(app, project, tmp_path, monkeypatch):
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
        'onshape_id': 'e.J/D', 'name': 'Motor Bracket', 'project_id': Project.query.first().id,
        'category': 'Shooter', **fields}, WEB)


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


def test_ai_can_get_printed_parts_but_not_print_or_remove_them():
    ours = [op.name for op in all_ops() if op.handler.__module__ == 'web.ops.printing']
    assert len(ours) == 16
    assert {name for name in ours if is_allowed(name, SOURCE_MCP)} == {
        'list_printed_parts', 'get_printed_part', 'list_prints_of_onshape_tab', 'add_printed_parts',
        'check_printed_parts', 'start_model_upload'}


class TestChanges:
    """Whether a model is still the shape in Onshape, going by its tab's change id."""

    @pytest.fixture
    def tabs(self, onshape, monkeypatch):
        """Onshape's list of tabs, which a test can edit. Everything else is sent the model."""
        versions, asked, model = {'e': 'm1', 'other': 'm1'}, [], OnshapeClient.get

        def get(url, params=None, **options):
            if not url.endswith('/contents'):
                return model(url, params, **options)
            asked.append(url)
            return json.dumps({'elements': [{'id': id, 'name': id, 'microversionId': version}
                                            for id, version in versions.items()]}).encode()
        monkeypatch.setattr(OnshapeClient, 'get', staticmethod(get))
        versions_and_asked = type('Tabs', (), {'versions': versions, 'asked': asked})
        return versions_and_asked

    @staticmethod
    def check():
        return run_op('check_printed_parts', {}, WEB)

    def test_not_known_until_got_with_the_tab_known(self, tabs):
        part = add()
        assert (part.shape, part.checked_at) == ('unknown', None)
        assert self.check().parts[0].shape == 'unknown'     # it may have changed before the check
        assert run_op('refresh_printed_part', {'id': part.id}, WEB).shape == 'current'

    def test_only_an_edit_to_its_own_tab_counts(self, tabs):
        self.check_with_nothing()
        part = add()
        tabs.versions['other'] = 'm2'
        assert self.check().parts[0].shape == 'current'
        tabs.versions['e'] = 'm3'
        assert run_op('get_printed_part', {'id': part.id}, WEB).shape == 'current'     # nobody has looked
        assert self.check().parts[0].shape == 'changed'
        assert run_op('refresh_printed_part', {'id': part.id}, WEB).shape == 'current'
        del tabs.versions['e']
        assert self.check().parts[0].shape == 'changed'

    @staticmethod
    def check_with_nothing():
        """What loading the document's parts does too: GPRO knows its tabs."""
        OnshapeLibrary.check_tabs('d', mentor=True)

    def test_an_edit_while_it_is_got_is_not_missed(self, tabs, monkeypatch):
        self.check_with_nothing()
        model = OnshapeClient.model

        def edited_meanwhile(*args):
            tabs.versions['e'] = 'm2'
            self.check_with_nothing()
            return model(*args)
        monkeypatch.setattr(OnshapeClient, 'model', staticmethod(edited_meanwhile))
        assert add().shape == 'changed'

    def test_one_call_a_document_however_many_parts(self, tabs):
        add(), add(name='Another')
        assert len(self.check().parts) == 2 and len(tabs.asked) == 1

    def test_checking_keeps_the_copy_of_the_parts(self, tabs):
        self.check_with_nothing()
        assert OnshapeLibrary.document('d')['loaded_at'] == 'today'
        assert OnshapeLibrary.part('e.J/D')['name'] == 'Part 1'

    def test_a_document_that_is_gone_does_not_stop_the_others(self, tabs, app):
        add()
        gone = db.session.get(PrintedPart, add(name='Gone').id)
        gone.document_id = 'deleted'
        db.session.commit()
        assert self.check().missed == ['Gone']
        PrintedPart.query.filter_by(name='Motor Bracket').delete()
        db.session.commit()
        with pytest.raises(OpNotFound):
            self.check()

    def test_the_pages_say_so(self, tabs, client, project):
        self.check_with_nothing()
        part = add()
        assert 'Check Prints for Changes (1 call)' in client.get(f'/projects/{project.id}').get_data(as_text=True)
        tabs.versions['e'] = 'm2'
        html = client.post('/prints/check', data={'project_id': project.id},
                           follow_redirects=True).get_data(as_text=True)
        assert '1 of 1 may be out of date' in html and 'May be out of date</span>' in html
        assert 'Get the latest before you print' in client.get(f'/prints/{part.id}').get_data(as_text=True)
        assert 'Check Prints for Changes' not in client.get('/search?q=motor').get_data(as_text=True)

    def test_claude_checks_only_with_a_yes(self, tabs):
        mcp = OpContext(source=SOURCE_MCP, mentor=True)
        assert run_op('check_printed_parts', {}, mcp).parts == []       # nothing to look at, so no calls
        add()
        with pytest.raises(OpInvalid, match='approved_calls: 1'):
            run_op('check_printed_parts', {}, mcp)
        assert tabs.asked == []
        checked = run_op('check_printed_parts', {'approved_calls': 1}, mcp)
        assert len(tabs.asked) == 1 and 'Motor Bracket' in render('check_printed_parts', checked, {})

    def test_claude_is_told(self, tabs):
        self.check_with_nothing()
        part = add()
        mcp = OpContext(source=SOURCE_MCP)
        listed = render('list_printed_parts', run_op('list_printed_parts', {}, mcp), {})
        assert f'{part.id}|Motor Bracket|Robot|Shooter|1.00 x 1.00 x 1.00|' in listed and 'same as Onshape' in listed
        assert f'page: /prints/{part.id}' in render(
            'get_printed_part', run_op('get_printed_part', {'id': part.id}, mcp), {})


def test_pages(onshape, slicer, client):
    client.post('/prints/add', data={'onshape_id': 'e.J/D', 'name': 'Motor Bracket',
                                     'project_id': Project.query.first().id, 'category': 'Shooter'})
    part = PrintedPart.query.one()
    html = client.get(f'/prints/{part.id}').get_data(as_text=True)
    assert 'Motor Bracket' in html and 'PETG' in html and '1.00"' in html
    for page in (f'/projects/{part.project_id}', '/search?q=motor'):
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


# --- A whole tab at once ---

def zipped(**files):
    content = io.BytesIO()
    with zipfile.ZipFile(content, 'w') as archive:
        for name, model in files.items():
            archive.writestr(name, model)
    return content.getvalue()


@pytest.fixture
def tab(onshape):
    """A tab of three parts. Onshape's file names lose the slash in one."""
    names = {'A': 'R01 Left raceway', 'B': 'R02 Lid, in/out', 'C': 'Radio strap'}
    OnshapeLibrary._save('document-d.json', {'loaded_at': 'today', 'parts': [{
        'id': f't.{id}', 'document': 'Robot', 'document_id': 'd', 'workspace_id': 'w',
        'element_id': 't', 'part_id': id, 'studio': 'Raceways', 'name': name, 'material': None,
    } for id, name in names.items()]})
    onshape.model = zipped(**{'Raceways - R01 Left raceway.stl': cube(),
                              'Raceways - R02 Lid, in_out.stl': cube(50.8),
                              'Raceways - Radio strap.stl': cube(76.2)})
    return onshape


def add_tab(*ids, **fields):
    return run_op('add_printed_parts', {
        'parts': [{'onshape_id': f't.{id}', 'name': f'Part {id}'} for id in ids],
        'project_id': Project.query.first().id, 'category': 'Raceways', **fields}, WEB)


def test_a_tab_comes_in_one_request(tab):
    made = add_tab('A', 'B', 'C')
    assert [(part.name, round(part.size[0])) for part in made.parts] == [
        ('Part A', 1), ('Part B', 2), ('Part C', 3)]
    assert made.missing == [] and made.parts[0].onshape_id == 't.A'
    [(url, params)] = tab.asked
    assert url == '/partstudios/d/d/w/w/e/t/stl'
    assert (params['grouping'], params['units'], params['mode']) == ('false', 'millimeter', 'binary')


def test_getting_a_tab_again_keeps_the_parts_and_their_names(tab):
    before = add_tab('A', 'B').parts
    tab.model = zipped(**{'Raceways - R01 Left raceway.stl': cube(101.6),
                          'Raceways - Radio strap.stl': cube()})
    made = add_tab('A', 'B', 'C')
    assert (made.parts[0].id, made.parts[0].name) == (before[0].id, 'Part A')
    assert made.parts[0].size[0] == pytest.approx(4, abs=.001)
    assert made.missing == ['R02 Lid, in/out']      # not sent this time, so left as it was
    assert PrintedPart.query.count() == 3


def renumber(**ids):
    """Give parts of the tab new ids, as Onshape can when a script is edited."""
    contents = OnshapeLibrary._contents('d')
    for part in contents['parts']:
        if part['part_id'] in ids:
            part['part_id'] = ids[part['part_id']]
            part['id'] = f't.{part["part_id"]}'
    OnshapeLibrary._save('document-d.json', contents)


def test_a_renumbered_part_keeps_its_print(tab, client):
    before = run_op('add_printed_parts', {'project_id': Project.query.first().id, 'category': 'Raceways', 'parts': [
        {'onshape_id': 't.A', 'name': 'R01 Right raceway'},
        {'onshape_id': 't.C', 'name': 'Radio strap'}]}, WEB).parts
    renumber(A='A2', C='C2')
    html = client.get('/prints/tab?id=t&document=d').get_data(as_text=True)
    assert html.count('found by its name') == 2
    made = add_tab('A2', 'B', 'C2')
    assert [part.id for part in made.parts][::2] == [part.id for part in before]
    assert [(part.name, part.onshape_id) for part in made.parts] == [
        ('R01 Right raceway', 't.A2'), ('Part B', 't.B'), ('Radio strap', 't.C2')]
    assert 'found by its name' not in client.get('/prints/tab?id=t&document=d').get_data(as_text=True)


def test_claude_updates_a_tab_only_with_a_yes(tab):
    before = add_tab('A', 'C').parts
    renumber(A='A2')
    tab.asked.clear()
    mcp = OpContext(source=SOURCE_MCP, actor='Claude for Sam', mentor=True)
    where = {'document_id': 'd', 'element_id': 't'}
    text = render('list_prints_of_onshape_tab', run_op('list_prints_of_onshape_tab', where, mcp), where)
    assert f't.C|{before[1].id}|Part C' in text
    asked = {'parts': [{'onshape_id': 't.B', 'name': 'Lid'}, {'onshape_id': 't.C', 'name': 'Another name'}],
             'project_id': Project.query.first().id, 'category': 'Raceways'}
    for approved in ({}, {'approved_calls': 1}):
        with pytest.raises(OpInvalid, match='approved_calls: 2'):
            run_op('add_printed_parts', {**asked, **approved}, mcp)
    assert not tab.asked
    tab.model = zipped(**{'Raceways - Radio strap.stl': cube()})
    text = render('add_printed_parts', run_op('add_printed_parts', {**asked, 'approved_calls': 2}, mcp), asked)
    assert len(tab.asked) == 1
    assert text.startswith('NOT GOT: R02 Lid, in/out.') and f'{before[1].id}|Part C|' in text   # its name is kept


def test_a_print_whose_part_is_still_there_is_not_taken(tab):
    before = run_op('add_printed_parts', {
        'project_id': Project.query.first().id, 'category': 'Raceways', 'parts': [{'onshape_id': 't.A', 'name': 'R02 Misnamed'},
                                          {'onshape_id': 't.C', 'name': 'Radio strap'}]}, WEB).parts
    made = add_tab('B', 'C')
    assert made.parts[0].id not in {part.id for part in before}


def test_names_that_cannot_be_told_apart_are_not_guessed(tab):
    tab.model = zipped(**{'Raceways - R01 Left raceway.stl': cube(),
                          'Raceways - Radio strap.stl': cube(), 'Raceways - Radio_strap.stl': cube(50)})
    assert add_tab('A', 'C').missing == ['Radio strap']


@pytest.mark.parametrize('model', [b'not a zip', zipped(), zipped(**{'Raceways - R01 Left raceway.stl': b'x'})])
def test_a_tab_with_nothing_to_print_adds_nothing(tab, model):
    tab.model = model
    with pytest.raises((OpInvalid, OpConflict)):
        add_tab('A', 'B')
    assert PrintedPart.query.count() == 0


def test_one_part_of_a_tab_is_asked_for_alone(tab):
    tab.model = cube()
    assert len(add_tab('A').parts) == 1
    assert '/partid/A/' in tab.asked[0][0]


def test_parts_of_different_tabs_are_refused(tab):
    contents = OnshapeLibrary._contents('d')
    contents['parts'][1]['element_id'] = 'other'
    OnshapeLibrary._save('document-d.json', contents)
    with pytest.raises(OpInvalid, match='one Onshape tab'):
        add_tab('A', 'B')
    assert not tab.asked


def test_the_tab_page(tab, client):
    assert '/prints/tab?' in client.get('/onshape/document?id=d&fragment').get_data(as_text=True)
    html = client.get('/prints/tab?id=t&document=d').get_data(as_text=True)
    assert 'R02 Lid, in/out' in html and 'Already in GPRO' not in html
    answer = client.post('/prints/tab', data={
        'document': 'd', 'tab': 't', 'part': ['t.A', 't.C'], 'name-t.A': 'R01 Right raceway',
        'name-t.B': 'x', 'name-t.C': 'Radio strap', 'project_id': Project.query.first().id, 'category': 'Raceways'}, follow_redirects=True)
    assert 'Got 2 parts' in answer.get_data(as_text=True)
    assert {part.name for part in PrintedPart.query} == {'R01 Right raceway', 'Radio strap'}
    assert 'Already in GPRO' in client.get('/prints/tab?id=t&document=d').get_data(as_text=True)
    assert client.get('/prints/tab?id=none&document=d').status_code == 404
    assert client.get('/prints/tab?id=t&document=none').status_code == 404


def test_the_picture_of_what_is_ready(onshape, slicer, client, monkeypatch):
    part, params = add(), {'strength': 'standard', 'filament': 'pla'}
    url = f'/api/ops/get_prepared_picture?id={part.id}&strength=standard&filament=pla&copies=1&orient=true'
    assert client.get(url).status_code == 404       # not ready yet
    monkeypatch.setattr(print_service.print_picture, 'add_picture', lambda content: (content + b'+', b'PNG'))
    run_op('prepare_print', {'id': part.id, **params}, WEB)
    assert client.get(url).data == b'PNG'
    assert run_op('download_print_file', {'id': part.id, **params}, WEB).content.endswith(b'+')


def test_how_much_goes_by_before_the_first_layer(onshape, monkeypatch):
    def kept(gcode):
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as made:
            made.writestr('Metadata/plate_1.gcode', gcode)
        monkeypatch.setattr(PrintService, 'kept', staticmethod(lambda name: out.getvalue()))
        PrintService.percent_before_printing.cache_clear()
        return PrintService.percent_before_printing('x')
    assert kept('M73 P0 R42\nG28\nM73 P14 R36\nM73 L1\nM73 P15 R35\nM73 L2\n') == 14
    assert kept('G28\n') == 0
    monkeypatch.setattr(PrintService, 'kept', staticmethod(lambda name: b'not a zip'))
    PrintService.percent_before_printing.cache_clear()
    assert PrintService.percent_before_printing('x') == 0
