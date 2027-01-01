"""A project's documents, which fpro.team keeps. It is stood in for (``fpro_docs``, in conftest.py)."""
import re
from pathlib import Path

import pytest

from web.mcp.render import render
from web.ops import SOURCE_MCP, SOURCE_WEB, OpConflict, OpContext, OpDenied, OpError, OpInvalid, OpNotFound, run_op
from web.services.document_service import SIGN_IN, UNREACHABLE

CLAUDE = OpContext(source=SOURCE_MCP, actor='Claude for Sam', person='Sam', ticket='sams-pass')
WEB = OpContext(source=SOURCE_WEB, actor='Sam', person='Sam')
VERSION = {'number': 1, 'kind': 'PDF', 'ending': 'pdf', 'shown': True, 'size': 2621440, 'by': 'Sam R.',
           'at': '2027-01-01T17:20:00+00:00', 'url': 'https://fpro.team/documents/7f3a/version/1'}
PLATE = {'id': '7f3a', 'name': 'Side plate', 'folder': '1', 'removed_by': None,
         'url': 'https://fpro.team/documents/7f3a', 'versions': [VERSION]}


def listed(fpro_docs, *documents):
    fpro_docs.answer = {'documents': list(documents), 'large': 10, 'largest': 30}


class TestAsking:

    def test_the_list_is_asked_for_each_time_for_the_person(self, app, project, fpro_docs):
        listed(fpro_docs, PLATE)
        found = run_op('list_documents', {'project_id': project.id}, CLAUDE)
        assert [document.name for document in found.documents] == ['Side plate'] and found.largest == 30
        run_op('list_documents', {'project_id': project.id, 'removed': True}, CLAUDE)
        assert fpro_docs.asked == [('', {'folder': str(project.id)}, 'sams-pass'),
                                   ('', {'folder': str(project.id), 'removed': '1'}, 'sams-pass')]

    def test_in_the_browser_the_pass_is_the_sessions(self, client, project, fpro_docs):
        reply = client.post('/api/ops/list_documents', json={'project_id': project.id})
        assert reply.status_code == 200 and fpro_docs.asked[0][2] == 'test-mentor'

    def test_a_new_document_says_its_project_and_a_newer_version_only_its_document(self, app, project, fpro_docs):
        fpro_docs.answer = {'url': 'https://fpro.team/api/documents/uploads/x', 'document': '7f3a', 'minutes': 15}
        with app.test_request_context(base_url='https://cnc.fpro.team'):
            new = run_op('start_document_upload', {'file_name': 'a.pdf', 'project_id': project.id}, CLAUDE)
            newer = run_op('start_document_upload', {'file_name': 'b.pdf', 'document_id': '7f3a'}, CLAUDE)
        assert new.page == f'https://cnc.fpro.team/projects/{project.id}' and newer.page is None
        (_, first, _), (_, second, _) = fpro_docs.asked
        assert first == {'file_name': 'a.pdf', 'folder': str(project.id), 'folder_name': 'Robot',
                         'folder_path': f'/projects/{project.id}'}
        assert second == {'file_name': 'b.pdf', 'document': '7f3a'}

    def test_an_upload_is_for_one_thing_that_exists(self, app, project, fpro_docs):
        for said in ({}, {'project_id': project.id, 'document_id': '7f3a'}):
            with pytest.raises(OpInvalid, match='which project'):
                run_op('start_document_upload', {'file_name': 'a.pdf', **said}, CLAUDE)
        for name, said in (('start_document_upload', {'file_name': 'a.pdf'}), ('list_documents', {})):
            with pytest.raises(OpNotFound, match='Project'):
                run_op(name, {'project_id': 999, **said}, CLAUDE)
        assert fpro_docs.asked == []

    @pytest.mark.parametrize('name, said, path, form', [
        ('rename_document', {'name': 'Plate'}, 'rename', {'name': 'Plate'}),
        ('use_document_version', {'version': 2}, 'use', {'version': '2'}),
        ('remove_document', {}, 'remove', {'document': '7f3a'}),
        ('put_back_document', {}, 'put-back', {'document': '7f3a'})])
    def test_changing_one(self, app, fpro_docs, name, said, path, form):
        fpro_docs.answer = PLATE
        with app.test_request_context():
            assert run_op(name, {'document_id': '7f3a', **said}, WEB).name == 'Side plate'
        assert fpro_docs.asked[0][:2] == (f'/7f3a/{path}', form)


class TestWhenItSaysNo:

    @pytest.mark.parametrize('status, error, words', [
        (400, OpInvalid, 'Only PDFs'), (413, OpInvalid, 'Only PDFs'), (403, OpDenied, SIGN_IN),
        (404, OpNotFound, 'Document not found'), (409, OpConflict, 'Only PDFs'), (410, OpConflict, 'Only PDFs')])
    def test_it_is_passed_on(self, app, project, fpro_docs, status, error, words):
        fpro_docs.refuse(status, 'Only PDFs')
        with pytest.raises(error, match=words):
            run_op('list_documents', {'project_id': project.id}, CLAUDE)

    @pytest.mark.parametrize('status', [401, 503])
    def test_what_only_an_admin_can_fix_is_not_shown(self, app, project, fpro_docs, status):
        fpro_docs.refuse(status, "This site's key is missing or wrong.")
        with pytest.raises(OpError) as problem:
            run_op('list_documents', {'project_id': project.id}, CLAUDE)
        assert problem.value.message == UNREACHABLE

    def test_no_answer_is_not_a_no_and_the_page_still_works(self, client, project, fpro_docs):
        fpro_docs.answer = OSError('down')
        reply = client.post('/api/ops/list_documents', json={'project_id': project.id})
        assert reply.json['message'] == UNREACHABLE
        assert 'id="documents"' in client.get(f'/projects/{project.id}').get_data(as_text=True)

    def test_the_page_does_not_wait_for_fpro_team(self, client, project, fpro_docs):
        client.get(f'/projects/{project.id}')
        assert fpro_docs.asked == []


class TestProjects:

    def test_a_new_name_is_told_and_nothing_else_is(self, app, project, fpro_docs):
        run_op('update_project', {'project_id': project.id, 'description': 'x'}, CLAUDE)
        assert fpro_docs.asked == []
        run_op('update_project', {'project_id': project.id, 'name': 'SVP'}, CLAUDE)
        assert fpro_docs.asked == [('/folder', {'folder': str(project.id), 'folder_name': 'SVP',
                                                'folder_path': f'/projects/{project.id}'}, 'sams-pass')]

    def test_it_is_renamed_even_if_fpro_team_is_down(self, app, project, fpro_docs):
        fpro_docs.answer = OSError('down')
        assert run_op('update_project', {'project_id': project.id, 'name': 'SVP'}, CLAUDE).name == 'SVP'

    def test_one_with_documents_is_not_deleted(self, app, project, fpro_docs):
        listed(fpro_docs, PLATE)
        with app.test_request_context(), pytest.raises(OpConflict, match='still has documents'):
            run_op('delete_project', {'project_id': project.id}, WEB)
        fpro_docs.answer = OSError('down')      # Which is no reason to keep an empty project
        with app.test_request_context():
            run_op('delete_project', {'project_id': project.id}, WEB)


class TestClaude:

    def test_a_connection_without_the_pass_is_told_to_wait(self, app, project, fpro_docs):
        with pytest.raises(OpInvalid, match='Try again in an hour'):
            run_op('list_documents', {'project_id': project.id}, OpContext(source=SOURCE_MCP, actor='Claude for Sam'))
        assert fpro_docs.asked == []

    def test_leaves_going_back_to_an_older_version_to_a_person(self, app):
        with pytest.raises(OpDenied):
            run_op('use_document_version', {}, CLAUDE)

    def test_can_remove_one_and_put_it_back_and_sees_which(self, app, fpro_docs):
        fpro_docs.answer = {**PLATE, 'removed_by': 'Sam R.'}
        said = render('remove_document', run_op('remove_document', {'document_id': '7f3a'}, CLAUDE), {})
        assert 'name: Side plate' in said and 'removed_by: Sam R.' in said
        fpro_docs.answer = PLATE
        said = render('put_back_document', run_op('put_back_document', {'document_id': '7f3a'}, CLAUDE), {})
        assert 'removed_by' not in said
        assert [(path, ticket) for path, _, ticket in fpro_docs.asked] == [
            ('/7f3a/remove', 'sams-pass'), ('/7f3a/put-back', 'sams-pass')]

    def test_is_told_how_to_send_a_file_and_what_if_it_cannot(self, app, project, fpro_docs):
        fpro_docs.answer = {'url': 'https://fpro.team/up', 'document': '7f3a', 'minutes': 15}
        with app.test_request_context():
            address = run_op('start_document_upload', {'file_name': 'a.pdf', 'project_id': project.id}, CLAUDE)
        said = render('start_document_upload', address, {})
        assert "curl -sS -T FILE 'https://fpro.team/up'" in said and f'/projects/{project.id}' in said

    def test_sees_the_newest_version_of_each(self, app, project, fpro_docs):
        listed(fpro_docs, {**PLATE, 'versions': [VERSION, {**VERSION, 'number': 2, 'by': 'Ana B.'}]})
        said = render('list_documents', run_op('list_documents', {'project_id': project.id}, CLAUDE), {})
        assert '7f3a|Side plate|PDF|2|2.5|Ana B.|2027-01-01|https://fpro.team/documents/7f3a' in said

    def test_the_pass_is_never_shown(self):
        assert 'sams-pass' not in repr(CLAUDE)


def test_the_client_is_as_it_was_copied():
    """It is fpro-website's file. Change it there, where it is tested, and copy it again. This only
    sees a difference on a computer that has both."""
    ours = Path(__file__).resolve().parents[2] / 'web' / 'fpro_documents.py'
    theirs = ours.parents[2] / 'fpro-website' / 'fpro' / 'documents' / 'client.py'
    if not theirs.exists():
        pytest.skip('fpro-website is not here')
    assert ours.read_text() == theirs.read_text()
    assert not re.search(r'FPRO_SITE_KEY\s*=\s*[\'"]', ours.read_text())
