"""Printing a file someone sent, with no Onshape: on the pages, and by Claude."""
import io
import json
import re

import pytest
import requests

from scripts.try_slicer import cube
from tests.mcp.test_mcp import call, fresh_limits, rpc, tokens  # noqa: F401 (fixtures)
from web.extensions import db
from web.models import PrintedPart
from web.ops import SOURCE_WEB, OpInvalid, run_op
from web.ops.core import OpContext
from web.routes import prints
from web.services import model_upload, original_file
from web.services.errors import NotFoundError
from web.services.onshape_client import OnshapeClient
from web.services.slicer_client import SlicerClient

WEB = OpContext(source=SOURCE_WEB, actor='Sam', mentor=True)
ADDRESS = 'https://fpro.team/api/documents/uploads/signed'


@pytest.fixture(autouse=True)
def nowhere_else(app, tmp_path, monkeypatch):
    """Files go in a folder of the test's own, and nothing may ask Onshape."""
    monkeypatch.setenv('PRINT_FILES_DIR', str(tmp_path / 'prints'))

    def refuse(*args, **options):
        raise AssertionError('Onshape was asked')
    monkeypatch.setattr(OnshapeClient, 'get', staticmethod(refuse))


@pytest.fixture(autouse=True)
def kept(fpro_docs, monkeypatch):
    """fpro.team's end of keeping a file. ``files`` is each one sent and its address; ``reply`` is the answer."""
    class Kept:
        files, reply = [], (201, {'id': '7f3a', 'removed_by': None})
    kept = Kept()
    kept.files = []
    fpro_docs.answer = {'url': ADDRESS, 'document': '7f3a', 'minutes': 15}

    def put(url, data, timeout, allow_redirects):
        kept.files.append((url, data))
        if isinstance(kept.reply, Exception):
            raise kept.reply
        response = requests.Response()
        response.status_code, answer = kept.reply
        response._content = json.dumps(answer).encode()
        return response
    monkeypatch.setattr(original_file.requests, 'put', put)
    return kept


def form(project, content=None, file_name='WCP-1600-009.stl', **fields):
    return {'file': (io.BytesIO(cube() if content is None else content), file_name), 'name': 'Spacer',
            'project_id': project.id, 'category': 'Bought', **fields}


def page(response):
    return response.get_data(as_text=True)


class TestPages:

    def test_a_file_becomes_a_part_to_print(self, client, project, monkeypatch):
        assert f'/prints/new?project_id={project.id}' in page(client.get(f'/projects/{project.id}'))
        html = page(client.get(f'/prints/new?project_id={project.id}'))
        assert f'<option value="{project.id}" selected>' in html and 'multipart/form-data' in html
        html = page(client.post('/prints/new', data=form(project), follow_redirects=True))
        part = PrintedPart.query.one()
        assert (part.name, part.file_name, part.category.name) == ('Spacer', 'WCP-1600-009.stl', 'Bought')
        assert part.size_mm == pytest.approx([25.4] * 3, abs=.01) and part.added_by == 'Test Mentor'
        assert 'WCP-1600-009.stl' in html and 'Replace the file' in html and 'Get it ready' in html
        assert 'Open in Onshape' not in html and 'Get the latest' not in html

        monkeypatch.setattr(SlicerClient, 'slice', staticmethod(
            lambda model, **choices: {'file': b'PK', 'seconds': 60, 'grams': 1.0}))
        ready = client.post('/api/ops/prepare_print', json={'id': part.id, 'copies': 8})
        assert ready.get_json()['data']['seconds'] == 60

    def test_it_is_listed_with_the_others(self, client, project):
        client.post('/prints/new', data=form(project))
        id = PrintedPart.query.one().id
        html = page(client.get(f'/projects/{project.id}'))
        assert f'/prints/{id}' in html and 'Check Prints for Changes' not in html and 'None' not in html
        assert f'/prints/{id}' in page(client.get('/search?q=spacer'))

    def test_an_stl_in_inches(self, client, project):
        client.post('/prints/new', data=form(project, cube(2), units='in'))
        assert PrintedPart.query.one().size_mm == [50.8, 50.8, 50.8]

    def test_a_file_that_is_no_good_keeps_what_was_typed(self, client, project):
        html = page(client.post('/prints/new', data=form(project, b'PK'), follow_redirects=True))
        assert 'Ask for it as a STEP or STL file' in html and 'value="Spacer"' in html
        assert 'Choose a file first' in page(client.post(
            '/prints/new', data={'name': 'x'}, follow_redirects=True))
        assert PrintedPart.query.count() == 0

    def test_a_file_that_is_too_big(self, client, project, monkeypatch):
        monkeypatch.setattr(prints, 'MOST_FILE_BYTES', -99_000)
        html = page(client.post('/prints/new', data=form(project, b'x' * 5000), follow_redirects=True))
        assert 'too big' in html and PrintedPart.query.count() == 0

    def test_a_corrected_file_keeps_the_part(self, client, project):
        client.post('/prints/new', data=form(project))
        id = PrintedPart.query.one().id
        client.post(f'/prints/{id}/file', data={'file': (io.BytesIO(cube(50.8)), 'v2.stl'), 'units': 'mm'})
        part = PrintedPart.query.one()
        assert (part.id, part.name, part.file_name) == (id, 'Spacer', 'v2.stl')
        assert part.size_mm == [50.8, 50.8, 50.8]

    def test_signed_out(self, anon_client, project):
        assert anon_client.get('/prints/new').status_code == 302
        anon_client.post('/prints/new', data=form(project))
        assert PrintedPart.query.count() == 0


class TestWithPartsFromOnshape:

    @pytest.fixture
    def both(self, client, project):
        client.post('/prints/new', data=form(project))
        uploaded = PrintedPart.query.one()
        drawn = PrintedPart(name='Drawn', project_id=project.id, category_id=uploaded.category_id,
                            document_id='d', workspace_id='w', element_id='e', onshape_part_id='J',
                            model='x', size_mm=[1, 1, 1], model_from=uploaded.model_from)
        db.session.add(drawn)
        db.session.commit()
        return uploaded.id, drawn.id

    def test_only_those_from_onshape_are_checked(self, both, client, project):
        assert 'Check Prints for Changes (1 call)' in page(client.get(f'/projects/{project.id}'))
        shapes = {part.id: part.shape for part in run_op('list_printed_parts', {}, WEB).parts}
        assert shapes == {both[0]: 'uploaded', both[1]: 'unknown'}

    def test_each_is_changed_where_it_came_from(self, both):
        with pytest.raises(OpInvalid, match='Replace its file'):
            run_op('refresh_printed_part', {'id': both[0]}, WEB)
        with pytest.raises(OpInvalid, match='comes from Onshape'):
            run_op('replace_printed_file', {'id': both[1], 'file': cube(), 'file_name': 'x.stl'}, WEB)


class TestClaude:

    @staticmethod
    def address(text):
        return re.search(r"curl -sS -T FILE 'http://localhost(/prints/upload/[^']+)'", text).group(1)

    def start(self, call, project, **fields):  # noqa: F811
        return call('start_model_upload', **{
            'file_name': 'spacer.stl', 'name': 'Spacer', 'project_id': project.id, 'category': 'Bought', **fields})

    def test_it_sends_the_file_to_an_address(self, call, anon_client, project):  # noqa: F811
        text, failed = self.start(call, project)
        assert not failed and f'/prints/new?name=Spacer&project_id={project.id}&category=Bought' in text
        assert PrintedPart.query.count() == 0
        sent = anon_client.put(self.address(text), data=cube())
        part = PrintedPart.query.one()
        assert sent.status_code == 200 and sent.content_type.startswith('text/plain')
        assert f'page: http://localhost/prints/{part.id}' in page(sent) and '1.00 x 1.00 x 1.00' in page(sent)
        assert (part.name, part.file_name, part.added_by) == ('Spacer', 'spacer.stl', 'Claude for Test Mentor')
        text, _ = call('get_printed_part', id=part.id)
        assert 'from a file, not Onshape' in text and 'in_onshape' not in text and 'file: spacer.stl' in text

    def test_an_address_makes_one_part(self, call, anon_client, project):  # noqa: F811
        address = self.address(self.start(call, project)[0])
        assert anon_client.put(address, data=b'nonsense').status_code == 400     # so it can be tried again
        assert anon_client.put(address, data=cube()).status_code == 200
        again = anon_client.put(address, data=cube(50.8))
        assert again.status_code == 409 and 'has been used' in page(again)
        assert PrintedPart.query.one().size_mm != [50.8, 50.8, 50.8]

    def test_the_wrong_units_are_put_right(self, call, anon_client, project):  # noqa: F811
        anon_client.put(self.address(self.start(call, project)[0]), data=cube(2))
        id = PrintedPart.query.one().id
        text, failed = call('start_model_upload', id=id, file_name='spacer.stl', units='in')
        assert not failed and '2.00 x 2.00 x 2.00' in page(anon_client.put(self.address(text), data=cube(2)))
        assert PrintedPart.query.one().id == id

    def test_an_address_that_is_old_or_made_up(self, call, anon_client, project, monkeypatch):  # noqa: F811
        address = self.address(self.start(call, project)[0])
        assert 'expired' in page(anon_client.put(address[:-3] + 'abc', data=cube()))
        monkeypatch.setattr(model_upload, 'MINUTES', -1)
        old = anon_client.put(address, data=cube())
        assert old.status_code == 403 and 'expired' in page(old) and PrintedPart.query.count() == 0

    def test_too_big(self, call, anon_client, project, monkeypatch):  # noqa: F811
        monkeypatch.setattr(prints, 'MOST_FILE_BYTES', 100)
        assert anon_client.put(self.address(self.start(call, project)[0]), data=cube()).status_code == 413

    @pytest.mark.parametrize('fields, why', [
        ({'name': None}, 'needs name'), ({'id': 'x'}, 'id alone'), ({'project_id': 999}, 'Project not found')])
    def test_it_is_told_what_is_missing_before_sending(self, call, project, fields, why):  # noqa: F811
        text, failed = self.start(call, project, **fields)
        assert failed and why in text

    def test_it_cannot_send_a_file_in_a_call(self, rpc):  # noqa: F811
        names = {tool['name'] for tool in rpc('tools/list').json['result']['tools']}
        assert 'start_model_upload' in names and not names & {'add_printed_file', 'replace_printed_file'}


class TestTheOriginal:
    """The file as it was sent is kept at fpro.team. Printing never depends on it."""

    def test_it_is_kept_apart_from_the_projects_documents(self, client, project, kept, fpro_docs):
        html = page(client.post('/prints/new', data=form(project), follow_redirects=True))
        assert kept.files == [(ADDRESS, cube())] and PrintedPart.query.one().original == '7f3a'
        (_, said, ticket), = fpro_docs.asked
        assert said == {'file_name': 'WCP-1600-009.stl', 'name': 'Spacer', 'folder': 'print-files',
                        'folder_name': '3D print files', 'folder_path': '/'} and ticket == 'test-mentor'
        assert 'href="https://fpro.team/documents/7f3a"' in html and "wasn't kept" not in html

    def test_a_corrected_file_is_a_newer_version(self, client, project, kept, fpro_docs):
        client.post('/prints/new', data=form(project))
        part, sent = PrintedPart.query.one(), {'file': (io.BytesIO(cube(50.8)), 'v2.stl'), 'units': 'mm'}
        client.post(f'/prints/{part.id}/file', data=sent)
        assert fpro_docs.asked[-1][1] == {'file_name': 'v2.stl', 'document': '7f3a'}
        assert kept.files[-1] == (ADDRESS, cube(50.8))

    def test_one_that_is_gone_there_is_started_again(self, client, project, kept, monkeypatch):
        client.post('/prints/new', data=form(project))

        def gone(*args, **options):
            raise NotFoundError('Document')
        monkeypatch.setattr(original_file.DocumentService, 'start_upload', staticmethod(gone))
        kept.reply = (201, {'id': 'b2'})
        client.post(f'/prints/{PrintedPart.query.one().id}/file', data={'file': (io.BytesIO(cube()), 'v2.stl')})
        assert PrintedPart.query.one().original == 'b2'

    @pytest.mark.parametrize('reply, why', [
        (requests.ConnectionError('down'), 'answer'), ((500, {}), 'answer'),
        ((413, {'error': 'This file is over 30 MB.'}), 'over 30 MB')])
    def test_if_it_cannot_be_kept_the_part_is_made_and_the_person_told(self, client, project, kept, reply, why):
        kept.reply = reply
        html = page(client.post('/prints/new', data=form(project), follow_redirects=True))
        part = PrintedPart.query.one()
        assert part.original is None and 'Original File' not in html
        assert re.search(rf"original file wasn\S*t kept: .*{why}", html) and 'Get it ready' in html

    def test_fpro_team_being_down_stops_nothing(self, client, project, kept, fpro_docs):
        fpro_docs.answer = OSError('down')
        html = page(client.post('/prints/new', data=form(project), follow_redirects=True))
        part = PrintedPart.query.one()
        assert part.original is None and kept.files == [] and 'The rest of GPRO works' not in html
        client.post(f'/prints/{part.id}/delete')
        assert PrintedPart.query.count() == 0

    def test_a_bad_file_is_not_kept(self, client, project, kept):
        client.post('/prints/new', data=form(project, b'PK'))
        assert kept.files == []

    def test_removing_the_part_removes_it_there(self, client, project, fpro_docs):
        client.post('/prints/new', data=form(project))
        client.post(f'/prints/{PrintedPart.query.one().id}/delete')
        assert fpro_docs.asked[-1][0] == '/7f3a/remove'

    def test_it_is_only_ever_sent_to_fpro_team(self, app, project, kept):
        part = run_op('add_printed_file', {
            'file': cube(), 'file_name': 'x.stl', 'name': 'X', 'project_id': project.id, 'category': 'Y',
            'keep_at': 'https://fpro.team.example.com/api/documents/uploads/x'}, WEB)
        assert part.not_kept and kept.files == []

    def test_claudes_is_kept_for_the_person_and_the_pass_is_not_in_the_address(
            self, call, anon_client, project, kept, fpro_docs):  # noqa: F811
        address = TestClaude.address(TestClaude().start(call, project)[0])
        assert fpro_docs.asked[0][2] and kept.files == []
        said = model_upload.ModelUpload.read(address.rsplit('/', 1)[1])
        assert said['keep_at'] == ADDRESS and fpro_docs.asked[0][2] not in json.dumps(said)
        answer = page(anon_client.put(address, data=cube()))
        assert kept.files == [(ADDRESS, cube())] and len(fpro_docs.asked) == 1
        assert 'original_file: https://fpro.team/documents/7f3a' in answer and 'tell_the_user' not in answer

    def test_claude_is_told_if_it_was_not_kept(self, call, anon_client, project, kept):  # noqa: F811
        address = TestClaude.address(TestClaude().start(call, project)[0])
        kept.reply = requests.Timeout('slow')
        answer = page(anon_client.put(address, data=cube()))
        assert "tell_the_user: The original file wasn't kept" in answer and PrintedPart.query.count() == 1
