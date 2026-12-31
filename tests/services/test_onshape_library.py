"""The Onshape library's saved copy: folders, documents, search, hiding. Onshape is faked."""
import json

import pytest

from tests.conftest import sign_in
from web.mcp.render import render
from web.ops.core import SOURCE_MCP, OpContext, OpInvalid, run_op
from web.onshape_url import linked_document
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.onshape_client import OnshapeClient
from web.models import OnshapeCall
from web.services.onshape_usage import OnshapeUsage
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
        calls, folder_names, tab_folders = [], True, None
        linked = {}     # documents made since the list was copied, by id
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
            elif url.startswith('/documents/') and url.count('/') == 2:
                answer = self.linked[url.split('/')[-1]]
            elif url.startswith('/globaltreenodes'):
                if not self.folder_names:
                    raise ConflictError('no')
                answer = {'pathToRoot': [
                    {'id': f, 'name': self.names[f], 'resourceType': 'folder'}
                    for f in self.paths[url.split('/')[-1]]] + [
                    {'id': TEAM_ID, 'name': 'FPro', 'resourceType': 'resourcecompanyowner'}]}
            elif url.endswith('/contents'):
                answer = {'elements': [{'id': 't1', 'name': 'Side Plate', 'microversionId': 'm1'},
                                       {'id': 't2', 'name': 'Part Studio 2'}],
                          'folders': self.tab_folders}
            elif url.startswith('/parts'):
                answer = self.parts
            else:
                return b'png'
            return json.dumps(answer).encode()

    fake = Fake()
    fake.calls = []
    fake.linked = {}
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
        ('Robot 2026', False), ('Side Plate', False)]   # an unnamed tab shows its document
    calls = len(copied.calls)
    Library.load_document('robot')
    assert len(copied.calls) == calls == 2


def test_loading_a_document_notes_the_change_ids_of_its_tabs(copied):
    assert Library.tabs('robot') == {'tabs': {}, 'tabs_checked_at': None}
    Library.load_document('robot')
    assert Library.tabs('robot')['tabs'] == {'t1': 'm1'}
    Library.add_part('robot', 'New Plate', part('t3', 'A', 'New Plate'))
    assert Library.tabs('robot')['tabs'] == {'t1': 'm1'} and Library.tabs('robot')['tabs_checked_at']


def test_pictures_are_fetched_when_asked_for_and_again_after_a_change(copied):
    copied.parts = [part('t1', 'A', 'Part 1'), part('t2', 'B', 'WCP-0123 Gear')]
    assert Library.load_document('robot')['pictures_to_get'] == 1    # not a bought part's
    copied.calls.clear()
    loaded = Library.load_pictures('robot')
    assert {p['name']: p['has_thumbnail'] for p in loaded['parts']} == {'Part 1': True, 'WCP-0123 Gear': False}
    assert loaded['pictures_to_get'] == 0 and len(copied.calls) == 1
    Library.load_pictures('robot')
    assert len(copied.calls) == 1
    assert Library.load_document('robot', refresh=True, mentor=True)['pictures_to_get'] == 0
    copied.parts = [part('t1', 'A', 'Part 1', version='v2')]
    assert Library.load_document('robot', refresh=True, mentor=True)['pictures_to_get'] == 1


def test_a_copy_made_when_pictures_came_with_the_parts_keeps_them(copied):
    Library.load_document('robot')
    Library.load_pictures('robot')
    contents = Library._contents('robot')
    for entry in contents['parts']:
        del entry['picture_kept']
    Library._save('document-robot.json', contents)
    assert Library.document('robot')['pictures_to_get'] == 0


def test_loading_stops_at_the_days_limit(app, copied):
    OnshapeUsage.update({'daily_per_person': 1})
    with OnshapeUsage.spending('Sam', 1, False, 'load_parts'):
        with pytest.raises(ConflictError, match='more than the 1 a day'):
            Library.load_document('robot')
        assert copied.calls == []
    Library.load_document('robot')
    copied.calls.clear()
    with OnshapeUsage.spending('Sam', 1, False, 'load_pictures'):
        assert Library.load_pictures('robot')['pictures_to_get'] == 1   # two wanted, one allowed
    assert len(copied.calls) == 1


def test_each_picture_is_put_down_to_whoever_asked(app, copied, monkeypatch):
    Library.load_document('robot')
    monkeypatch.setattr(OnshapeClient, 'get', staticmethod(
        lambda url, **options: OnshapeUsage.record('GET', url, 200) or b'png'))
    with OnshapeUsage.spending('Sam', 1, False, 'load_pictures'):
        Library.load_pictures('robot')
    assert [(c.who, c.subject) for c in OnshapeCall.query] == [('Sam', 'Robot 2026')] * 2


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
    assert page.index('Refresh This Document') < page.index('2 parts')
    assert page.index('2 parts') < page.index('Left') < page.index('Right') < page.index('id="bought-robot"') < page.index('WCP-0990')


def in_folder(name, *items):
    """A folder of tabs as Onshape gives it. Its top one is called something too."""
    return {'btType': 'BTElementGroup-1458', 'groupName': name, 'groups': [
        {'btType': 'BTDocumentElementReference-2484', 'elementId': item} if isinstance(item, str) else item
        for item in items]}


def test_tabs_in_an_onshape_folder_are_together_on_the_page(copied, client):
    copied.tab_folders = in_folder('ROOT', in_folder('Chassis', in_folder('Rails', 't2')), 't1')
    folders = {p['name']: p['tab_folder'] for p in Library.load_document('robot')['parts']}
    assert folders == {'Part 1': '', 'Bracket': 'Chassis / Rails'} and len(copied.calls) == 2
    page = client.get('/onshape/?folder=f26&open=robot').data.decode()
    assert 'ROOT' not in page
    assert page.index('Side Plate') < page.index('Chassis / Rails') < page.index('id="folder-robot-1"') < page.index('Bracket')


def test_a_copy_made_before_folders_were_kept_still_opens(copied, client):
    Library.load_document('robot')
    contents = Library._contents('robot')
    for entry in contents['parts']:
        del entry['tab_folder']
    Library._save('document-robot.json', contents)
    assert 'Side Plate' in client.get('/onshape/?folder=f26&open=robot').data.decode()


def test_claude_sees_tabs_folders_and_parts_without_calling_onshape(copied):
    copied.tab_folders = in_folder('ROOT', in_folder('Chassis', 't1'), 't2')
    copied.parts = [part('t1', 'A', 'Left'), part('t1', 'B', 'Right'), part('t2', 'C', 'WCP-0990')]

    def say(name, **params):
        return render(name, run_op(name, params, OpContext(source=SOURCE_MCP, actor='Claude for Sam')), params)

    assert 'press Load Parts' in say('get_onshape_document', id='robot')
    Library.load_document('robot')
    copied.calls.clear()
    text = say('get_onshape_document', id='robot')
    assert 't1|Chassis|Side Plate|Left (A), Right (B)' in text and '<tab_id>.<id>' in text
    assert text.index('Left (A)') < text.index('bought parts') < text.index('WCP-0990')
    found = say('browse_onshape', query='left', everywhere=True)
    assert 'robot|Robot 2026|Chassis|Side Plate|Left|t1.A' in found and 'add_onshape_document' not in found
    assert 'add_onshape_document' in say('browse_onshape', query='wcp-1627', everywhere=True)
    assert copied.calls == []


def test_claude_loads_a_document_only_with_a_yes(copied):
    copied.parts = [part('t1', 'A', 'Left')]
    copied.calls.clear()

    def load(mentor=True, **params):
        return run_op('load_onshape_document', {'id': 'robot', **params}, OpContext(source=SOURCE_MCP, mentor=mentor))

    for params in ({}, {'approved_calls': 1}):
        with pytest.raises(OpInvalid, match='approved_calls: 2'):
            load(**params)
    assert copied.calls == []
    load(approved_calls=2)
    assert len(copied.calls) == 2
    load()      # already here, so it costs nothing
    with pytest.raises(OpInvalid, match='approved_calls: 2'):
        load(refresh=True)
    with pytest.raises(OpInvalid, match='Only a mentor'):
        load(mentor=False, refresh=True, approved_calls=2)
    assert len(copied.calls) == 2
    load(refresh=True, approved_calls=2)
    assert len(copied.calls) == 4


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
    sign_in(student, add_user('Student'))
    assert b'Refresh Document List' in client.get('/onshape/').data
    assert b'Refresh Document List' not in student.get('/onshape/').data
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


NEW = 'adb6f978ab2cc54858418891'
LINK = f'https://cad.onshape.com/documents/{NEW}/w/f3b03e8d41179e9ba5322ca6/e/50e3c84a838b4db792631da1'


@pytest.mark.parametrize('link, id', [
    (LINK, NEW), (f' {LINK}?renderMode=0#x ', NEW), (f'https://cad.onshape.com/documents/{NEW}', NEW),
    (f'https://cad.onshape.com/documents/d/{NEW}/v/1', NEW), (f'fpro.onshape.com/documents/{NEW}', NEW),
    (NEW, None), ('https://cad.onshape.com/documents?nodeId=1&resourceType=folder', None),
    (f'https://example.com/documents/{NEW}', None), (f'https://onshape.com.example.com/documents/{NEW}', None),
    (f'https://cad.onshape.com/documents/{NEW}0', None)])
def test_which_links_go_to_a_document(link, id):
    assert linked_document(link) == id


def test_a_document_is_added_by_its_link_without_copying_the_list(copied):
    copied.linked[NEW] = document(NEW, 'WCP-1627', 'bought')
    copied.paths['bought'], copied.names['bought'] = ['bought', 'f27'], 'Bought Parts'
    copied.names['f27'] = '2027'
    try:
        added = Library.add_by_link(LINK)
    finally:
        del copied.paths['bought'], copied.names['bought'], copied.names['f27']
    assert (added['name'], names(added['trail']), len(added['parts'])) == ('WCP-1627', ['2027', 'Bought Parts'], 2)
    assert len(copied.calls) == 4 and '/documents' not in copied.calls
    assert names(Library.browse()['folders']) == ['2026', '2027']
    Library.add_by_link(LINK)       # here already, so free
    assert len(copied.calls) == 4


def test_adding_to_a_folder_gpro_knows_or_none_takes_three_calls(copied):
    other = NEW[::-1]
    copied.linked = {NEW: document(NEW, 'Arm', 'shoot'), other: document(other, 'Loose')}
    Library.add_by_link(LINK)
    assert len(copied.calls) == 3 and names(Library.browse('shoot')['documents']) == ['Arm', 'Hood']
    copied.calls.clear()
    assert Library.add_by_link(f'https://cad.onshape.com/documents/{other}')['trail'] == []
    assert len(copied.calls) == 3


@pytest.mark.parametrize('item', [document(NEW, 'Secret', owner='someone'), document(NEW, 'Secret', trash=True)])
def test_a_document_that_is_not_fpros_is_not_added_or_named(copied, item):
    copied.linked[NEW] = item
    with pytest.raises(InvalidError, match='FPro owns') as refused:
        Library.add_by_link(LINK)
    assert 'Secret' not in str(refused.value)
    assert NEW not in Library._tree()['documents'] and len(copied.calls) == 1


def test_a_bad_link_or_one_over_the_days_limit_costs_nothing(app, copied):
    with pytest.raises(InvalidError, match='not a link'):
        Library.add_by_link('https://cad.onshape.com/documents')
    OnshapeUsage.update({'daily_per_person': 3})
    with OnshapeUsage.spending('Sam', 1, False, 'add_document'):
        with pytest.raises(ConflictError, match='needs 4 Onshape calls'):
            Library.add_by_link(LINK)
    assert copied.calls == []


def test_a_link_into_a_hidden_folder_shows_a_student_nothing(copied):
    copied.linked[NEW] = document(NEW, 'Arm', 'shoot')
    Library.set_hidden('f26', True)
    for _ in range(2):      # new to GPRO, then not
        with pytest.raises(NotFoundError):
            Library.add_by_link(LINK)
    assert len(copied.calls) == 1
    assert Library.add_by_link(LINK, mentor=True)['name'] == 'Arm'


def test_claude_adds_a_document_only_with_a_yes_to_the_calls(copied):
    copied.linked[NEW] = document(NEW, 'Arm', 'shoot')
    ctx = OpContext(source=SOURCE_MCP, actor='Claude for Sam')

    def add(**more):
        arguments = {'link': LINK, **more}
        return render('add_onshape_document', run_op('add_onshape_document', arguments, ctx), arguments)

    with pytest.raises(OpInvalid, match='approved_calls: 4'):
        add()
    with pytest.raises(OpInvalid, match='agreed to 2'):
        add(approved_calls=2)
    assert copied.calls == []
    assert 'name: Arm' in add(approved_calls=4) and len(copied.calls) == 3
    assert 'Side Plate' in add() and len(copied.calls) == 3      # free, so nothing to agree to


def test_a_student_can_add_a_document_from_the_page(app, copied, add_user):
    student = app.test_client()
    sign_in(student, add_user('Student'))
    assert b'id="add-document-form"' in student.get('/onshape/').data
    copied.linked[NEW] = document(NEW, 'Arm', 'shoot')
    answer = student.post('/api/ops/add_onshape_document', json={'link': LINK})
    assert answer.status_code == 200 and answer.get_json()['data']['id'] == NEW
    assert 'folder=shoot' in student.get(f'/onshape/document?id={NEW}').location
