"""The Onshape library's saved copy: folders, documents, search, hiding. Onshape is faked."""
import json

import pytest

from tests.conftest import sign_in
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import TEAM_ID, OnshapeLibrary as Library


def document(id, name, parent=None, owner=TEAM_ID, trash=False):
    return {'id': id, 'name': name, 'parentId': parent, 'owner': {'id': owner}, 'trash': trash,
            'defaultWorkspace': {'id': f'w-{id}'}, 'modifiedAt': '2026-12-22T10:00:00.000+00:00'}


def part(studio, part_id, name, version='v1'):
    return {'elementId': studio, 'partId': part_id, 'name': name, 'bodyType': 'solid',
            'microversionId': version, 'thumbnailInfo': {'sizes': [
                {'size': '300x170', 'href': f'https://cad.onshape.com/api/thumbnails/{studio}{version}'}]}}


@pytest.fixture
def onshape(app, monkeypatch, tmp_path):
    """FPro with 2026 / Shooter inside it, 21 loose documents (so two pages), and
    documents that must not be copied."""
    class Fake:
        calls, folder_names = [], True
        parts = [part('t1', 'A', 'Part 1'), part('t2', 'B', 'Bracket')]
        documents = [document('robot', 'Robot 2026', 'f26'), document('hood', 'Hood', 'shoot'),
                     document('mine', 'Private', owner='someone'),
                     document('gone', 'Old', trash=True),
                     *(document(f'x{n}', f'Loose {n:02}') for n in range(21))]
        paths = {'f26': ['f26'], 'shoot': ['shoot', 'f26']}
        names = {'f26': '2026', 'shoot': 'Shooter'}

        def get(self, url, params=None, **options):
            self.calls.append(url)
            if url == '/documents':
                start = params['offset']
                more = start + 20 < len(self.documents)
                answer = {'items': self.documents[start:start + 20], 'next': 'more' if more else None}
            elif url.startswith('/globaltreenodes'):
                if not self.folder_names:
                    raise ConflictError('no')
                answer = {'pathToRoot': [
                    {'id': f, 'name': self.names[f], 'resourceType': 'folder'}
                    for f in self.paths[url.split('/')[-1]]] + [
                    {'id': TEAM_ID, 'name': 'FPro', 'resourceType': 'resourcecompanyowner'}]}
            elif url.endswith('/elements'):
                answer = [{'id': 't1', 'name': 'Side Plate'}, {'id': 't2', 'name': 'Part Studio 2'}]
            elif url.startswith('/parts'):
                answer = self.parts
            else:
                return b'png'
            return json.dumps(answer).encode()

    fake = Fake()
    fake.calls = []
    fake.forgotten = []
    monkeypatch.setattr(Library, 'folder', tmp_path)
    monkeypatch.setattr(OnshapeClient, 'get', staticmethod(fake.get))
    monkeypatch.setattr(OnshapeClient, 'forget', staticmethod(fake.forgotten.append))
    return fake


@pytest.fixture
def copied(onshape):
    Library.refresh_folders()
    onshape.calls.clear()
    return onshape


def names(items):
    return [item['name'] for item in items]


def test_only_the_teams_own_documents_are_copied_from_every_page(copied):
    kept = Library._tree()['documents']
    assert len(kept) == 23 and not {'mine', 'gone'} & set(kept)


def test_folders_nest_like_onshape_without_calling_it(copied):
    top = Library.browse()
    assert names(top['folders']) == ['2026'] and len(top['documents']) == 21
    inside = Library.browse('f26')
    assert (names(inside['folders']), names(inside['documents'])) == (['Shooter'], ['Robot 2026'])
    assert names(Library.browse('shoot')['trail']) == ['2026', 'Shooter']
    assert copied.calls == []


def test_documents_survive_without_folder_names(onshape):
    """The call that names folders isn't in Onshape's published API."""
    onshape.folder_names = False
    Library.refresh_folders()
    assert names(Library.browse('f26')['documents']) == ['Robot 2026']


def test_loading_a_document_happens_once(copied):
    assert Library.document('robot')['loaded_at'] is None
    loaded = Library.load_document('robot')
    assert [(p['title'], p['has_thumbnail']) for p in loaded['parts']] == [
        ('Robot 2026', True), ('Side Plate', True)]   # an unnamed tab shows its document
    calls = len(copied.calls)
    Library.load_document('robot')
    assert len(copied.calls) == calls == 4


def test_refresh_is_for_mentors_and_drops_old_geometry_only_after_a_change(copied):
    Library.load_document('robot')
    copied.forgotten.clear()
    with pytest.raises(InvalidError):
        Library.load_document('robot', refresh=True)
    Library.load_document('robot', refresh=True, mentor=True)
    assert copied.forgotten == []
    copied.parts = [part('t1', 'A', 'Part 1', 'v2')]
    assert len(Library.load_document('robot', refresh=True, mentor=True)['parts']) == 1
    assert copied.forgotten == ['robot']


def test_search_covers_a_folder_and_below_or_everywhere(copied):
    Library.load_document('hood')
    found = Library.browse('f26', 'side plate')
    assert [p['document'] for p in found['parts']] == ['Hood']
    assert names(Library.browse('f26', 'loose 03')['documents']) == []
    assert names(Library.browse('f26', 'loose 03', everywhere=True)['documents']) == ['Loose 03']


def test_a_document_opens_to_a_row_for_each_tab_with_bought_ones_apart(copied, client):
    copied.parts = [part('t1', 'A', 'Left'), part('t1', 'B', 'Right'), part('t2', 'C', 'WCP-0990')]
    Library.load_document('robot')
    assert b'data-from="/onshape/document?id=robot&amp;fragment=1"' in client.get('/onshape/?folder=f26').data
    page = client.get('/onshape/?folder=f26&open=robot&open=nope').data.decode()
    assert 'data-from' not in page and '1 bought item' in page
    assert page.index('2 parts') < page.index('Left') < page.index('Right') < page.index('id="bought-robot"') < page.index('WCP-0990')


def test_a_hidden_folder_hides_all_below_it_from_all_but_mentors(copied):
    Library.load_document('hood')
    Library.set_hidden('f26', True)
    Library.refresh_folders()   # stays hidden
    assert Library.browse()['folders'] == []
    found = Library.browse(query='hood')
    assert found['documents'] == found['parts'] == []
    for look in (lambda: Library.browse('shoot'), lambda: Library.document('hood'),
                 lambda: Library.load_document('hood'), lambda: Library.part('t1.A'),
                 lambda: Library.picture('t1.A')):
        with pytest.raises(NotFoundError):
            look()
    assert names(Library.browse(mentor=True)['folders']) == ['2026']
    assert Library.part('t1.A', mentor=True)['name'] == 'Part 1'


def test_pages_for_a_student_and_a_mentor(app, copied, client, add_user):
    student = app.test_client()
    sign_in(student, add_user('Student', email='s@example.com'))
    assert b'Refresh Folders' in client.get('/onshape/').data
    assert b'Refresh Folders' not in student.get('/onshape/').data
    assert b'Load Parts' in student.get('/onshape/?folder=f26').data
    assert student.post('/api/ops/refresh_onshape_folders', json={}).status_code == 403
    assert student.post('/api/ops/hide_onshape_folder',
                        json={'id': 'f26', 'hidden': True}).status_code == 403
    client.post('/api/ops/hide_onshape_folder', json={'id': 'f26', 'hidden': True})
    assert b'2026</a>' in client.get('/onshape/').data
    assert b'2026</a>' not in student.get('/onshape/').data
    assert b'Robot 2026' not in student.get('/search?q=robot&fragment=1').data
    assert student.get('/onshape/?folder=f26').status_code == 302
    assert client.get('/onshape/?folder=f26').status_code == 200
