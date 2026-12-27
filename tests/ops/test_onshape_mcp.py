"""Claude sending parts to Onshape: it can, but not without a person's yes, and never by accident."""
import pytest

from tests import factories as f
from tests.ops.test_onshape_update import (  # noqa: F401
    DOCUMENT_ID, MCP, WEB, edit, onshape, plate, state)
from web.extensions import db
from web.mcp.render import render
from web.models import OnshapeLink
from web.ops import OpConflict, OpInvalid, run_op


def say(name, part, **more):
    """What Claude reads."""
    arguments = {'part_id': part.id, **more}
    return render(name, run_op(name, arguments, MCP), arguments)


@pytest.fixture
def changed(plate):  # noqa: F811
    edit(plate, f.circle(0.75, f.single(2, 2)))
    return plate


def test_an_update_without_a_yes_is_refused_and_says_what_to_do(changed, onshape):  # noqa: F811
    with pytest.raises(OpInvalid) as refused:
        say('update_onshape_part', changed)
    assert "needs the user's approval" in refused.value.message and 'approved_calls: 2' in refused.value.message
    with pytest.raises(OpInvalid, match='agreed to 1'):
        say('update_onshape_part', changed, approved_calls=1)
    assert onshape.calls == [] and state(changed)[0] == 'changed'


def test_the_free_check_says_what_changes_and_to_ask(changed, onshape):  # noqa: F811
    text = say('check_onshape_update', changed)
    assert '1 hole 1" to 0.75"' in text and 'ASK THE USER' in text and 'approved_calls: 2' in text
    assert 'left this year' in text and 'for them today' in text
    assert onshape.calls == []


def test_with_a_yes_it_is_sent(changed, onshape):  # noqa: F811
    assert 'Updated in Onshape, in the same tab' in say('update_onshape_part', changed, approved_calls=2)
    assert len(onshape.calls) == 2 and state(changed) == ('current', [])
    assert 'nothing to update' in say('check_onshape_update', changed)
    assert 'Nothing was sent' in say('update_onshape_part', changed) and len(onshape.calls) == 2


def test_someones_changes_are_not_undone_even_with_a_yes_to_the_calls(changed, onshape):  # noqa: F811
    onshape.features[0]['entities'][-1]['geometry']['radius'] = 0.001
    before = onshape.shapes()
    text = say('update_onshape_part', changed, approved_calls=2)
    assert text.startswith('NOT UPDATED.') and 'DESTROYS' in text and 'Do not decide for them' in text
    assert 'overwrite: ["Plate sketch"]' in text and onshape.shapes() == before
    # A guess at what to overwrite is no use: it has to be what the refusal named
    assert say('update_onshape_part', changed, approved_calls=2, overwrite=['true']).startswith('NOT UPDATED.')
    assert onshape.shapes() == before
    # And agreeing to lose changes isn't agreeing to the calls
    with pytest.raises(OpInvalid, match='approval'):
        say('update_onshape_part', changed, overwrite=['Plate sketch'])
    assert 'Updated' in say('update_onshape_part', changed, approved_calls=2, overwrite=['Plate sketch'])


def test_removing_a_hole_warns_about_mates(plate):  # noqa: F811
    edit(plate)
    text = say('check_onshape_update', plate)
    assert '## WARNINGS' in text and 'mate' in text and '1 hole removed' in text


def test_a_part_sent_before_changes_were_kept_warns_first(changed, onshape):  # noqa: F811
    link = OnshapeLink.query.one()
    link.sent = link.sent_name = link.sent_at = None
    db.session.commit()
    text = say('check_onshape_update', changed)
    assert 'GPRO cannot tell' in text and 'up to 5' in text and 'approved_calls: 5' in text
    text = say('update_onshape_part', changed, approved_calls=5)
    assert 'DESTROYS' in text and onshape.calls == []
    assert 'Updated' in say('update_onshape_part', changed, approved_calls=5, overwrite=['changes GPRO cannot see'])


def test_it_stops_if_it_turns_out_to_need_more_than_was_agreed(changed, onshape):  # noqa: F811
    """Someone deleted a feature, so more has to be put back than the check could know."""
    onshape.features = onshape.features[:1]
    edited = run_op('update_onshape_part', {'part_id': changed.id}, WEB).edited
    onshape.calls.clear()
    with pytest.raises(OpConflict, match='needs 3 Onshape calls, not 2'):
        say('update_onshape_part', changed, approved_calls=2, overwrite=edited)
    assert len(onshape.calls) == 1 and len(onshape.features) == 1


def test_uploading_needs_a_yes_and_a_place(add_part, add_job, sample_material, sample_end_mill, onshape, plate):  # noqa: F811
    part = add_part('Second', sample_material)
    add_job(part, 'Cut', 'cut', sample_end_mill, [plate.jobs[0].operations[-1]])
    text = say('check_onshape_upload', part)
    assert 'approved_calls: 5' in text and 'which document' in text
    where = {'document_id': DOCUMENT_ID}
    with pytest.raises(OpInvalid, match='approved_calls: 5'):
        say('upload_part_to_onshape', part, **where)
    with pytest.raises(OpInvalid, match='approved_calls: 6'):      # A new document is one more
        say('upload_part_to_onshape', part, new_document={'name': 'New'}, approved_calls=5)
    assert onshape.calls == [] and OnshapeLink.query.count() == 1
    assert 'In Onshape: https://' in say('upload_part_to_onshape', part, approved_calls=5, **where)


def test_a_part_onshape_would_refuse_says_why_not_to_ask(plate, onshape):  # noqa: F811
    edit(plate, f.line(f.straight(1, 1), f.straight(2, 1), compensation='interior'))
    text = say('check_onshape_update', plate)
    assert 'can_update: false' in text and 'not closed' in text and 'ASK' not in text
    with pytest.raises(OpInvalid, match='not closed'):
        say('update_onshape_part', plate, approved_calls=9)


def test_choosing_a_document_is_short_and_free(plate, onshape):  # noqa: F811
    text = render('browse_onshape', run_op('browse_onshape', {}, MCP), {})
    assert f'{DOCUMENT_ID}|Robot' in text and onshape.calls == []


def test_a_person_in_gpro_is_not_asked_for_approved_calls(changed):
    assert run_op('update_onshape_part', {'part_id': changed.id}, WEB).updated
