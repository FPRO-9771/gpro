"""Uploading a part to Onshape and the link it leaves. Onshape is stood in for."""
import pytest

from onshape_export import sender
from tests import factories as f
from web.extensions import db
from web.models import OnshapeLink, Part
from web.ops import SOURCE_WEB, OpConflict, OpContext, OpInvalid, OpNotFound, run_op
from web.services.errors import ConflictError
from web.services.onshape_library import TEAM_ID, OnshapeLibrary
from web.services.part_service import PartService

WEB = OpContext(source=SOURCE_WEB, actor='Sam')
DOCUMENT_ID = 'a' * 24
DOCUMENT = f'https://cad.onshape.com/documents/{DOCUMENT_ID}/w/{"b" * 24}'
NEW_ID = '9' * 24
TAB = 'c' * 24


@pytest.fixture
def plate(add_part, add_job, sample_material, sample_end_mill):
    part = add_part('Plate', sample_material)
    add_job(part, 'Cut', 'cut', sample_end_mill, [
        f.circle(1, f.single(2, 2)),
        f.line(f.straight(0.5, 0.5), f.straight(4, 0.5), f.straight(4, 4), f.straight(0.5, 4),
               f.straight(0.5, 0.5), compensation='exterior')])
    return part


@pytest.fixture
def onshape(monkeypatch, tmp_path):
    """Answers as Onshape would, with one document in the library, and one in a hidden folder. Set ``fail`` to a step, or ``during`` to run something mid-way."""
    class Onshape:
        calls, fail, during = [], None, None

    state = Onshape()
    state.owner = TEAM_ID
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    OnshapeLibrary._save('tree.json', {
        'refreshed_at': 'now', 'hidden': ['secret'], 'folders': {'secret': {'name': 'Secret', 'parent': None}},
        'documents': {DOCUMENT_ID: {'name': 'Robot', 'parent': None, 'workspace_id': 'b' * 24},
                      'e' * 24: {'name': 'Hidden', 'parent': 'secret', 'workspace_id': 'b' * 24}}})
    state.calls = []

    def call(method, path, body=None):
        step = ('features' if path.endswith('/features') else 'name' if path.startswith('/metadata')
                else 'document' if path == '/documents'
                else 'tab' if method == 'POST' else 'find')
        state.calls.append(step)
        if step == 'document':
            state.made = body
        if state.during:
            state.during()
        if step == state.fail:
            raise ConflictError('Onshape said no.')
        return {'features': {'feature': {'featureId': 'F'}, 'featureState': {'featureStatus': 'OK'}},
                'document': {'id': NEW_ID, 'defaultWorkspace': {'id': 'b' * 24}, 'owner': {'id': state.owner}},
                'tab': {'id': TAB}, 'name': {}, 'find': [{'partId': 'JHD', 'microversionId': 'd' * 24, 'elementId': TAB,
                          'name': 'Part 1', 'bodyType': 'solid'}]}[step]
    monkeypatch.setattr(sender, 'call', call)
    return state


def upload(part, document_id=DOCUMENT_ID, ctx=WEB):
    return run_op('upload_part_to_onshape', {'part_id': part.id, 'document_id': document_id}, ctx)


def check(part):
    return run_op('check_onshape_upload', {'part_id': part.id}, WEB)


def test_upload_saves_the_link(plate, onshape):
    before = plate.version
    link = upload(plate)
    assert onshape.calls == ['tab', 'features', 'features', 'find', 'name']
    assert link.url == f'{DOCUMENT}/e/{TAB}'
    assert (link.onshape_part_id, link.microversion) == ('JHD', 'd' * 24)
    assert (link.linked_by, link.finished, link.changed_in_gpro) == ('Sam', True, False)
    assert link.made_in == 'gpro'
    assert run_op('get_onshape_link', {'part_id': plate.id}, WEB).link == link
    assert db.session.get(Part, plate.id).version == before == link.part_version


def test_a_linked_part_is_not_uploaded_again(plate, onshape):
    upload(plate)
    onshape.calls.clear()
    with pytest.raises(OpConflict, match=f'already in Onshape: {DOCUMENT}'):
        upload(plate)
    assert onshape.calls == []
    result = check(plate)
    assert not result.can_upload and result.link.finished
    assert [p.message for p in result.problems] == [f'This part is already in Onshape: {DOCUMENT}/e/{TAB}']


def test_a_second_upload_is_refused_while_the_first_runs(plate, onshape):
    refused = []

    def again():
        onshape.during = None
        with pytest.raises(OpConflict) as error:
            upload(plate)
        refused.append(error.value.message)
    onshape.during = again
    assert upload(plate).finished
    assert 'has not finished' in refused[0]
    assert onshape.calls.count('tab') == 1


def test_two_links_to_one_part_are_impossible(plate):
    db.session.add_all([OnshapeLink(part_id=plate.id, document_id='a', workspace_id='b') for _ in range(2)])
    with pytest.raises(Exception, match='(?i)unique'):
        db.session.commit()
    db.session.rollback()


@pytest.mark.parametrize('step, leaves_a_tab', [('tab', False), ('features', True), ('find', True)])
def test_a_failed_upload_leaves_no_link_and_says_what_is_left(plate, onshape, step, leaves_a_tab):
    onshape.fail = step
    with pytest.raises(OpConflict) as error:
        upload(plate)
    assert error.value.message.startswith('Onshape said no.')
    assert (f'{DOCUMENT}/e/{TAB}' in error.value.message) == leaves_a_tab
    assert OnshapeLink.query.count() == 0
    onshape.fail = None
    assert upload(plate).finished


def test_a_blocked_part_costs_no_calls(sample_part, sample_job, onshape):
    with pytest.raises(OpInvalid, match='no outline'):
        upload(sample_part)
    assert onshape.calls == [] and OnshapeLink.query.count() == 0
    result = check(sample_part)
    assert not result.can_upload and result.link is None
    assert result.problems[0].severity == 'error'


@pytest.mark.parametrize('document_id', ['f' * 24, 'e' * 24])
def test_only_documents_the_user_can_see_in_the_library(plate, onshape, document_id):
    """One that isn't FPro's is never in the library; one in a hidden folder is for mentors."""
    with pytest.raises(OpNotFound):
        upload(plate, document_id)
    assert onshape.calls == [] and OnshapeLink.query.count() == 0


def test_a_mentor_can_use_a_hidden_folder(plate, onshape):
    assert upload(plate, 'e' * 24, OpContext(source=SOURCE_WEB, mentor=True)).finished


def upload_new(part, name='Arm 2027', folder_id=None, ctx=WEB):
    return run_op('upload_part_to_onshape', {
        'part_id': part.id, 'new_document': {'name': name, 'folder_id': folder_id}}, ctx)


@pytest.mark.parametrize('folder_id', [None, 'arm'])
def test_upload_into_a_new_document(plate, onshape, folder_id):
    """It is FPro's, not public, in the folder asked for, and listed at once."""
    tree = OnshapeLibrary._tree()
    tree['folders']['arm'] = {'name': 'Arm', 'parent': None}
    OnshapeLibrary._save('tree.json', tree)
    link = upload_new(plate, folder_id=folder_id)
    assert onshape.calls == ['document', 'tab', 'features', 'features', 'find', 'name']
    assert onshape.made == {'name': 'Arm 2027', 'isPublic': False, 'ownerId': TEAM_ID, 'ownerType': 1,
                            **({'parentId': 'arm'} if folder_id else {})}
    assert link.finished and link.document_id == NEW_ID and link.url.endswith(f'/e/{TAB}')
    listed = {d['id']: d['name'] for d in OnshapeLibrary.browse(folder_id)['documents']}
    assert listed[NEW_ID] == 'Arm 2027'
    assert OnshapeLibrary.place(NEW_ID)['workspace_id'] == 'b' * 24


def documents(folder_id=None):
    listing = run_op('browse_onshape', {'folder_id': folder_id}, WEB)
    return {document.name: document for document in listing.documents}


def test_a_document_made_for_a_part_opens_that_part(plate, onshape):
    """GPRO knows what it put in it, so nothing has to be loaded."""
    upload_new(plate)
    made = documents()['Arm 2027']
    assert made.part_count == 1 and [p.id for p in made.only_part.gpro_parts] == [plate.id]
    document = run_op('get_onshape_document', {'id': NEW_ID}, WEB)
    assert document.loaded_at and [p.gpro_parts[0].id for p in document.parts] == [plate.id]


def test_a_document_with_other_parts_opens_its_list(plate, onshape):
    other = {'id': 'x.JHD', 'document': 'Robot', 'document_id': DOCUMENT_ID, 'workspace_id': 'b' * 24,
             'element_id': 'x', 'part_id': 'JHD', 'studio': 'Arm', 'name': 'Part 1'}
    OnshapeLibrary._save(f'document-{DOCUMENT_ID}.json', {'loaded_at': 'today', 'parts': [other]})
    upload(plate)
    robot = documents()['Robot']
    assert robot.part_count == 2 and robot.only_part is None
    assert [part.id for part in robot.gpro_parts] == [plate.id]


def test_a_document_never_loaded_is_not_taken_to_hold_only_the_upload(plate, onshape):
    upload(plate)
    robot = documents()['Robot']
    assert robot.part_count is None and robot.only_part is None and robot.gpro_parts


def test_two_clicks_make_one_new_document(plate, onshape):
    refused = []

    def again():
        onshape.during = None
        assert check(plate).link.url is None        # There is no document yet
        with pytest.raises(OpConflict) as error:
            upload_new(plate)
        refused.append(error.value.message)
    onshape.during = again
    assert upload_new(plate).finished
    assert 'has not finished' in refused[0] and 'None' not in refused[0]
    assert onshape.calls.count('document') == 1


@pytest.mark.parametrize('step, left', [('document', False), ('tab', True), ('features', True)])
def test_a_failed_new_document_says_to_delete_it(plate, onshape, step, left):
    onshape.fail = step
    with pytest.raises(OpConflict) as error:
        upload_new(plate)
    assert (f'Delete this unfinished document before trying again: https://cad.onshape.com/documents/{NEW_ID}'
            in error.value.message) == left
    assert OnshapeLink.query.count() == 0
    assert NEW_ID not in OnshapeLibrary._tree()['documents']


def test_a_new_document_that_is_not_fpros_is_refused(plate, onshape):
    onshape.owner = 'someone'
    with pytest.raises(OpConflict, match='somewhere else. Delete it'):
        upload_new(plate)
    assert onshape.calls == ['document'] and OnshapeLink.query.count() == 0


def test_new_documents_only_go_where_the_user_can_see(plate, onshape):
    for folder_id in ('secret', 'nowhere'):
        with pytest.raises(OpNotFound):
            upload_new(plate, folder_id=folder_id)
    for place in ({}, {'document_id': DOCUMENT_ID, 'new_document': {'name': 'Both'}},
                  {'new_document': {'name': ''}}):
        with pytest.raises(OpInvalid):
            run_op('upload_part_to_onshape', {'part_id': plate.id, **place}, WEB)
    assert onshape.calls == []


def test_the_link_knows_the_gpro_part_has_changed(plate, onshape):
    upload(plate)
    PartService.update(plate.id, {'name': 'Plate 2'})
    assert check(plate).link.changed_in_gpro


def test_unlinking_allows_another_upload(plate, onshape):
    upload(plate)
    run_op('unlink_onshape_part', {'part_id': plate.id}, WEB)
    assert check(plate).can_upload
    assert upload(plate).finished
    run_op('unlink_onshape_part', {'part_id': plate.id}, WEB)
    with pytest.raises(OpNotFound):
        run_op('unlink_onshape_part', {'part_id': plate.id}, WEB)


def test_a_copy_is_not_linked_and_deleting_a_part_forgets_its_link(plate, onshape):
    upload(plate)
    assert check(PartService.duplicate(plate.id)).link is None
    PartService.delete(plate.id)
    assert OnshapeLink.query.count() == 0


def test_an_upload_over_the_days_limit_is_refused_before_any_call(plate, onshape):
    from web.services.onshape_usage import OnshapeUsage
    needed = check(plate).calls
    OnshapeUsage.update({'daily_per_person': needed - 1})
    with pytest.raises(OpConflict, match=f'needs {needed} Onshape calls'):
        upload(plate)
    assert onshape.calls == [] and OnshapeLink.query.count() == 0
    OnshapeUsage.update({'daily_per_person': needed})
    upload(plate)
    assert len(onshape.calls) == needed
