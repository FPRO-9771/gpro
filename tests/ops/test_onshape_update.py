"""Sending a part to Onshape again. Onshape is stood in for by one that keeps features and changes them."""
import copy
import json

import pytest

from onshape_export import sender
from tests import factories as f
from web.extensions import db
from web.models import OnshapeLink, Part
from web.ops import SOURCE_MCP, SOURCE_WEB, OpConflict, OpContext, OpInvalid, run_op
from web.services.errors import ConflictError
from web.services.job_service import JobService
from web.services.onshape_client import OnshapeClient
from web.services.onshape_export_service import UNSEEN, OnshapeExportService
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_usage import OnshapeUsage

WEB = OpContext(source=SOURCE_WEB, actor='Sam', user_id='sam')
MCP = OpContext(source=SOURCE_MCP, actor='Claude for Sam', user_id='sam')
DOCUMENT_ID, WORKSPACE, TAB = 'a' * 24, 'b' * 24, 'c' * 24


class Onshape:
    """One Part Studio. ``refuse`` is the number of changes it takes before it says no."""

    def __init__(self):
        self.features, self.calls, self.names, self.refuse, self.made = [], [], {}, None, 0

    def call(self, method, path, body=None):
        self.calls.append((method, path.split(TAB)[-1]))
        where = path.split(TAB)[-1]
        if path.startswith('/metadata'):
            self.names[where or 'tab'] = body['properties'][0]['value']
            return {}
        if method == 'GET' and where == '/features':
            return {'features': copy.deepcopy(self.features)}
        if method == 'GET':
            return [{'partId': 'JHD', 'microversionId': 'd' * 24, 'elementId': TAB, 'name': 'Part 1', 'bodyType': 'solid'}]
        if '/features' not in where:
            return {'id': TAB}
        if self.refuse is not None:
            if not self.refuse:
                raise ConflictError('Onshape said no.')
            self.refuse -= 1
        if method == 'DELETE':
            gone = where.split('/')[-1]
            assert not any(gone in json.dumps(x['parameters']) for x in self.features), 'Still used'
            self.features = [x for x in self.features if x['featureId'] != gone]
            return {}
        feature = copy.deepcopy(body['feature'])
        assert '{{' not in json.dumps(feature) and '_key' not in json.dumps(feature)
        if where == '/features':
            self.made += 1
            feature['featureId'] = f'F{self.made}'
            self.features.append(feature)
        else:
            at = [x['featureId'] for x in self.features].index(where.split('/')[-1])
            assert feature['featureId'] == self.features[at]['featureId']
            self.features[at] = feature
        return {'feature': feature, 'featureState': {'featureStatus': 'OK'}}

    def shapes(self, features=None):
        """What it holds, whatever the ids."""
        return {x['name']: sorted(json.dumps(e['geometry'], sort_keys=True) for e in x['entities'])
                if 'entities' in x else [p.get('expression', p.get('value')) for p in x['parameters']]
                for x in (self.features if features is None else features)}


@pytest.fixture
def onshape(monkeypatch, tmp_path):
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    monkeypatch.setattr(OnshapeClient, 'forget', staticmethod(lambda document_id: None))
    OnshapeLibrary._save('tree.json', {'refreshed_at': 'now', 'hidden': [], 'folders': {}, 'documents': {
        DOCUMENT_ID: {'name': 'Robot', 'parent': None, 'workspace_id': WORKSPACE}}})
    state = Onshape()
    monkeypatch.setattr(sender, 'call', lambda *args, **kwargs: state.call(*args, **kwargs))
    return state


OUTLINE = f.line(f.straight(0.5, 0.5), f.straight(4, 0.5), f.straight(4, 4), f.straight(0.5, 4),
                 f.straight(0.5, 0.5), compensation='exterior')


@pytest.fixture
def plate(add_part, add_job, sample_material, sample_end_mill, onshape):
    """A plate with a hole, in Onshape."""
    part = add_part('Plate', sample_material)
    add_job(part, 'Cut', 'cut', sample_end_mill, [f.circle(1, f.single(2, 2)), OUTLINE])
    upload(part)
    onshape.calls.clear()
    return part


def upload(part):
    return run_op('upload_part_to_onshape', {'part_id': part.id, 'document_id': DOCUMENT_ID}, WEB)


def edit(part, *operations):
    """Save a part's only job with other operations; the outline keeps its id."""
    saved = part.jobs[0].operations
    run_op('update_job', {'job_id': part.jobs[0].id, 'operations': [*operations, saved[-1]]}, WEB)


def state(part):
    link = run_op('get_onshape_link', {'part_id': part.id}, WEB).link
    return link.state, link.changes


def update(part, **more):
    return run_op('update_onshape_part', {'part_id': part.id, **more}, WEB)


def test_edit_and_send_again_as_often_as_you_like(plate, onshape, add_part, add_job, sample_material):
    """One GPRO part, one tab, and at every step just what a new upload would have made."""
    tab = OnshapeLink.query.one().element_id
    steps = [
        [f.circle(0.5, f.single(2, 2))],
        [f.circle(0.5, f.single(1, 1)), f.circle(0.5, f.single(2, 2))],
        [f.circle(0.5, f.single(2, 2)), f.circle(1, f.single(3, 3), depth=0.06)],
        [f.circle(1, f.single(3, 3), depth=0.03)],
        [f.circle(0.25, f.linear(1, 1, 'x+', 0.5, 5))],
        [],
    ]
    for operations in steps:
        edit(plate, *operations)
        assert state(plate)[0] == 'changed'
        needed = run_op('check_onshape_update', {'part_id': plate.id}, WEB).calls
        onshape.calls.clear()
        assert update(plate).updated
        assert len(onshape.calls) == needed
        assert state(plate) == ('current', [])
        fresh = OnshapeExportService._export(plate, linked=True).features
        assert onshape.shapes().keys() == {d['feature']['name'] for d in fresh}
        assert onshape.shapes() == onshape.shapes([definition['feature'] for definition in fresh])
    assert OnshapeLink.query.one().element_id == tab


def test_one_changed_hole_is_two_calls(plate, onshape):
    edit(plate, f.circle(0.75, f.single(2, 2)))
    assert state(plate) == ('changed', ['1 hole 1" to 0.75"'])
    update(plate)
    assert [call[0] for call in onshape.calls] == ['GET', 'POST']


def test_nothing_to_update_costs_nothing(plate, onshape):
    assert not update(plate).updated and onshape.calls == []
    run_op('update_part', {'part_id': plate.id, 'category': 'Elsewhere'}, WEB)
    assert state(plate) == ('current', []) and not update(plate).updated and onshape.calls == []


def test_a_new_name_goes_too(plate, onshape):
    assert onshape.names == {'/p/JHD': 'Plate'}
    run_op('update_part', {'part_id': plate.id, 'name': 'Side Plate'}, WEB)
    assert state(plate) == ('changed', ['name'])
    update(plate)
    assert onshape.names == {'/p/JHD': 'Side Plate', 'tab': 'Side Plate'} and state(plate)[0] == 'current'


def test_what_someone_changed_in_onshape_is_not_undone_unasked(plate, onshape):
    onshape.features[0]['entities'][-1]['geometry']['radius'] = 0.001
    edit(plate, f.circle(0.75, f.single(2, 2)))
    before = onshape.shapes()
    result = update(plate)
    assert (result.updated, result.edited) == (False, ['Plate sketch'])
    assert onshape.shapes() == before and state(plate)[0] == 'changed'
    assert update(plate, overwrite=['Something else']).edited == ['Plate sketch']
    assert update(plate, overwrite=result.edited).updated
    assert state(plate)[0] == 'current' and onshape.shapes() != before


def test_a_feature_deleted_in_onshape_is_put_back_if_asked(plate, onshape):
    edit(plate, f.circle(0.75, f.single(2, 2)), f.circle(1, f.single(3, 3), depth=0.03))
    update(plate)
    onshape.features = onshape.features[:2]
    edit(plate, f.circle(0.5, f.single(2, 2)), f.circle(1, f.single(3, 3), depth=0.03))
    edited = update(plate).edited
    assert edited == ['Pocket 0.03 deep sketch', 'Pocket 0.03 deep']
    assert update(plate, overwrite=edited).updated
    assert len(onshape.features) == 4


def test_a_fillet_someone_added_is_left_alone(plate, onshape):
    onshape.features.append({'featureId': 'X', 'name': 'Fillet 1', 'btType': 'BTMFeature-134', 'parameters': []})
    edit(plate, f.circle(0.75, f.single(2, 2)))
    assert update(plate).updated and onshape.features[-1]['name'] == 'Fillet 1'


def test_an_update_that_stops_part_way_carries_on(plate, onshape):
    edit(plate, f.circle(0.75, f.single(2, 2)), f.circle(1, f.single(3, 3), depth=0.03))
    onshape.refuse = 2
    with pytest.raises(OpConflict, match='said no'):
        update(plate)
    assert state(plate)[0] == 'changed'
    onshape.refuse = None
    onshape.calls.clear()
    assert update(plate).updated
    assert len(onshape.calls) == 2 and len(onshape.features) == 4     # Only what was still to do


def test_a_part_onshape_would_refuse_costs_no_calls(plate, onshape):
    edit(plate, f.line(f.straight(1, 1), f.straight(2, 1), compensation='interior'))
    check = run_op('check_onshape_update', {'part_id': plate.id}, WEB)
    assert not check.can_update and 'not closed' in check.problems[0].message
    with pytest.raises(OpInvalid, match='not closed'):
        update(plate)
    assert onshape.calls == [] and state(plate) == ('changed', ['not finished'])


def test_the_days_limit_is_checked_first(plate, onshape):
    edit(plate, f.circle(0.75, f.single(2, 2)))
    OnshapeUsage.update({'daily_per_person': 1})
    with pytest.raises(OpConflict, match='needs 2 Onshape calls'):
        update(plate)
    assert onshape.calls == []


def test_a_part_uploaded_before_this_is_taken_over(plate, onshape):
    link = OnshapeLink.query.one()
    link.sent = link.sent_name = link.sent_at = None
    db.session.commit()
    assert state(plate) == ('current', [])
    edit(plate, f.circle(0.75, f.single(2, 2)))
    assert state(plate) == ('unknown', [])
    assert run_op('check_onshape_update', {'part_id': plate.id}, WEB).calls is None
    ids = {e['entityId'] for e in onshape.features[0]['entities']}
    assert update(plate).edited == [UNSEEN] and onshape.calls == []
    assert update(plate, overwrite=[UNSEEN]).updated and state(plate) == ('current', [])
    assert {e['entityId'] for e in onshape.features[0]['entities']} == ids and len(onshape.features) == 2


def test_only_parts_gpro_uploaded(plate, sample_part, onshape):
    with pytest.raises(OpInvalid, match='not been uploaded'):
        update(sample_part)
    OnshapeLink.query.one().made_in = 'onshape'
    db.session.commit()
    assert state(plate)[0] == 'imported'
    with pytest.raises(OpInvalid, match='imported'):
        update(plate)
    assert onshape.calls == []


def test_a_fault_in_comparing_never_breaks_a_page(plate, client, monkeypatch):
    edit(plate, f.circle(0.75, f.single(2, 2)))
    monkeypatch.setattr(OnshapeExportService, '_export_update', staticmethod(lambda *a: 1 / 0))
    assert client.get(f'/parts/{plate.id}').status_code == 200
    assert client.get(f'/projects/{plate.project_id}').status_code == 200


def test_pages_and_claude_say_it_is_out_of_date(plate, client):
    from web.mcp.render import render
    edit(plate, f.circle(0.75, f.single(2, 2)))
    assert 'Out of date' in client.get(f'/projects/{plate.project_id}').get_data(as_text=True)
    page = client.get(f'/parts/{plate.id}').get_data(as_text=True)
    assert 'id="onshapeUpdate"' in page and 'Out of date: 1 hole' in page
    listed = render('list_parts', run_op('list_parts', {'project_id': plate.project_id}, MCP), {})
    assert 'out of date' in listed
    read = render('get_part', run_op('get_part', {'part_id': plate.id}, MCP), {})
    assert 'onshape: out of date: 1 hole 1" to 0.75"' in read


def test_validating_says_what_onshape_would_refuse(plate):
    from web.mcp.render import render
    edit(plate, f.line(f.straight(1, 1), f.straight(2, 1), compensation='interior'))
    said = render('validate_part', run_op('validate_part', {'part_id': plate.id}, MCP), {})
    assert 'valid: true' in said and 'Onshape would refuse' in said and 'not closed' in said


# --- Deleting and restoring ---

def test_claude_deletes_a_part_only_by_id_and_name(plate):
    with pytest.raises(OpInvalid, match="name too"):
        run_op('delete_part', {'part_id': plate.id}, MCP)
    with pytest.raises(OpInvalid, match='called "Plate"'):
        run_op('delete_part', {'part_id': plate.id, 'name': 'Other'}, MCP)
    assert db.session.get(Part, plate.id)
    assert run_op('delete_part', {'part_id': plate.id, 'name': 'plate'}, MCP).name == 'Plate'
    listed = run_op('list_deleted_parts', {}, MCP).parts
    assert [(p.name, p.deleted_by) for p in listed] == [('Plate', 'Claude for Sam')]


def test_a_restored_part_is_as_it_was_and_still_linked(plate, onshape):
    part_id, before = plate.id, run_op('get_part', {'part_id': plate.id}, WEB).model_dump(exclude={'modified_at'})
    run_op('delete_part', {'part_id': part_id}, WEB)
    db.session.expunge_all()
    assert db.session.get(Part, part_id) is None and OnshapeLink.query.count() == 0
    after = run_op('restore_part', {'part_id': part_id}, WEB).model_dump(exclude={'modified_at'})
    assert after == before and run_op('list_deleted_parts', {}, WEB).parts == []
    part = db.session.get(Part, part_id)
    edit(part, f.circle(0.75, f.single(2, 2)))
    assert update(part).updated and len(onshape.features) == 2


def test_restoring_when_the_tool_and_material_have_gone(plate):
    from web.models import Material, Tool
    part_id = plate.id
    run_op('delete_part', {'part_id': part_id}, WEB)
    Tool.query.delete()
    Material.query.delete()
    db.session.commit()
    part = run_op('restore_part', {'part_id': part_id}, WEB)
    assert part.material_id is None and part.jobs[0].tool_id is None


def test_the_deleted_parts_page(plate, client):
    part_id = plate.id
    client.post(f'/parts/{part_id}/delete')
    assert 'Plate' in client.get('/parts/deleted').get_data(as_text=True)
    assert client.post(f'/parts/deleted/{part_id}/restore').headers['Location'].endswith(f'/parts/{part_id}')
    assert 'Nothing here' in client.get('/parts/deleted').get_data(as_text=True)


def test_moving_a_part_to_another_season(plate):
    season = run_op('create_season', {'name': '2028'}, WEB)
    project = run_op('create_project', {'name': 'Robot', 'season_id': season.id}, WEB)
    assert run_op('update_part', {'part_id': plate.id, 'project_id': project.id}, MCP).season.name == '2028'
    assert [p.id for p in run_op('list_parts', {'season_id': season.id}, MCP).parts] == [plate.id]
