"""Tests for the op API: GET /api/ops and /api/ops/<name>.

Op behaviour is tested in tests/ops. These tests cover the HTTP adapter:
how input arrives, how output and errors are shaped, and file downloads.
"""
import io
import zipfile

import pytest

from tests import factories as f
from tests.conftest import sign_in
from web.extensions import db
from web.ops import SOURCE_WEB, all_ops, is_allowed


def call(client, name, data=None):
    return client.post(f'/api/ops/{name}', json=data if data is not None else {})


class TestOpList:

    def test_lists_every_op_as_a_tool_definition(self, client):
        response = client.get('/api/ops')

        assert response.status_code == 200
        ops = response.get_json()['data']['ops']
        assert [o['name'] for o in ops] == [o.name for o in all_ops() if is_allowed(o.name, SOURCE_WEB)]
        assert {'name', 'description', 'inputSchema', 'outputSchema', 'annotations'} <= set(ops[0])


class TestCallOp:

    def test_success_envelope(self, client, sample_part):
        response = call(client, 'get_part', {'part_id': sample_part.id})

        assert response.status_code == 200
        body = response.get_json()
        assert body['status'] == 'ok'
        assert body['data']['name'] == 'Test Part'

    def test_save_job(self, client, sample_job):
        response = call(client, 'update_job', {
            'job_id': sample_job.id,
            'name': 'API Updated Name',
            'operations': [f.drill(f.single(3.0, 3.0))],
        })

        assert response.status_code == 200
        data = response.get_json()['data']
        assert data['name'] == 'API Updated Name'
        assert data['operations'][0]['points'][0]['id'].startswith('pt_')
        assert 'modified_at' in data

    def test_preview_job(self, client, sample_job, machine_settings):
        response = call(client, 'preview_job', {'job_id': sample_job.id})

        assert response.status_code == 200
        assert response.get_json()['data']['svg'].startswith('<svg')

    def test_validate_job(self, client, sample_job, machine_settings):
        response = call(client, 'validate_job', {'job_id': sample_job.id})

        assert response.status_code == 200
        assert response.get_json()['data'] == {'valid': True, 'errors': [], 'warnings': []}

    def test_unknown_op_is_404(self, client):
        response = call(client, 'no_such_op')

        assert response.status_code == 404
        assert response.get_json()['code'] == 'not_found'

    def test_missing_record_is_404(self, client):
        response = call(client, 'get_part', {'part_id': 'nonexistent'})

        assert response.status_code == 404
        body = response.get_json()
        assert body['status'] == 'error'
        assert body['message'] == 'Part not found'

    def test_invalid_input_is_400_with_field_details(self, client, sample_part):
        response = call(client, 'update_part', {'part_id': sample_part.id, 'name': ''})

        assert response.status_code == 400
        body = response.get_json()
        assert body['code'] == 'invalid_input'
        assert body['details'][0]['field'] == 'name'
        assert 'name' in body['message']

    def test_invalid_operation_names_the_point(self, client, sample_job):
        response = call(client, 'update_job', {
            'job_id': sample_job.id,
            'operations': [f.drill(f.single(1.0, 1.0), {'type': 'single', 'x': 'left', 'y': 2.0})],
        })

        assert response.status_code == 400
        assert response.get_json()['details'][0]['field'] == 'operations.0.drill.points.1.single.x'

    @pytest.mark.parametrize('kwargs', [{}, {'data': 'not json', 'content_type': 'application/json'}])
    def test_missing_or_broken_body_is_invalid_input(self, client, kwargs):
        response = client.post('/api/ops/get_part', **kwargs)

        assert response.status_code == 400
        assert response.get_json()['code'] == 'invalid_input'

    def test_conflict_is_409(self, client, sample_part):
        response = call(client, 'delete_material', {'material_id': sample_part.material_id})

        assert response.status_code == 409
        assert response.get_json()['code'] == 'conflict'


class TestGet:
    """Read and output ops can be called as plain links."""

    def test_read_op_with_query_string(self, client, sample_part):
        response = client.get(f'/api/ops/get_part?part_id={sample_part.id}')

        assert response.status_code == 200
        assert response.get_json()['data']['id'] == sample_part.id

    def test_query_string_values_are_coerced(self, client, sample_material, sample_tool):
        response = client.get(
            f'/api/ops/get_cutting_params?material_id={sample_material.id}&tool_id={sample_tool.id}'
        )

        assert response.status_code == 200
        assert response.get_json()['data']['feed_rate'] == 2.0

    @pytest.mark.parametrize('name', ['update_part', 'delete_part', 'create_tool'])
    def test_ops_that_change_data_refuse_get(self, client, sample_part, name):
        response = client.get(f'/api/ops/{name}?part_id={sample_part.id}')

        assert response.status_code == 405

    def test_unknown_op_is_404(self, client):
        assert client.get('/api/ops/no_such_op').status_code == 404


class TestDownload:

    def test_download_gcode(self, client, sample_job, machine_settings, general_settings):
        """The download op is delivered as a ZIP with main file and config."""
        response = client.get(f'/api/ops/download_gcode?job_id={sample_job.id}')

        assert response.status_code == 200
        assert response.content_type == 'application/zip'
        assert 'attachment' in response.headers.get('Content-Disposition', '')
        assert 'Test_Part_Drill.zip' in response.headers.get('Content-Disposition', '')

        with zipfile.ZipFile(io.BytesIO(response.data), 'r') as zf:
            filenames = zf.namelist()
            assert any('main.tap' in f for f in filenames)
            assert any('config.txt' in f for f in filenames)

            for filename in filenames:
                if 'main.tap' in filename:
                    assert 'G90' in zf.read(filename).decode('utf-8')
                elif 'config.txt' in filename:
                    config = zf.read(filename).decode('utf-8')
                    assert 'G-CODE GENERATION CONFIG' in config
                    assert 'RAW OPERATIONS' in config

    def test_download_part(self, client, sample_job, machine_settings, general_settings):
        """A part is delivered as one ZIP with a numbered folder per job."""
        response = client.get(f'/api/ops/download_part?part_id={sample_job.part_id}')

        assert response.status_code == 200
        assert 'Test_Part.zip' in response.headers.get('Content-Disposition', '')
        with zipfile.ZipFile(io.BytesIO(response.data), 'r') as zf:
            assert '1_Test_Part_Drill/main.tap' in zf.namelist()

    def test_download_gcode_no_material(self, client, add_part, add_job, sample_tool):
        job = add_job(add_part('No Material'), 'Drill', 'drill', sample_tool, [])

        response = client.get(f'/api/ops/download_gcode?job_id={job.id}')

        assert response.status_code == 400
        assert 'material' in response.get_json()['message'].lower()

    def test_download_gcode_no_drill_tool(self, client, sample_part, add_job):
        job = add_job(sample_part, 'Drill', 'drill', None, [])

        response = client.get(f'/api/ops/download_gcode?job_id={job.id}')

        assert response.status_code == 400
        assert 'tool' in response.get_json()['message'].lower()

    def test_download_gcode_not_found(self, client):
        response = client.get('/api/ops/download_gcode?job_id=nonexistent')

        assert response.status_code == 404


class TestAuth:

    def test_signed_out_calls_get_a_401_in_json_not_a_redirect(self, anon_client):
        for response in (anon_client.get('/api/ops'),
                         anon_client.post('/api/ops/list_parts', json={})):
            assert response.status_code == 401
            body = response.get_json()
            assert body['code'] == 'signed_out'
            assert 'signed out' in body['message']

    def test_a_removed_user_is_signed_out_at_once(self, app, client, mentor):
        assert client.get('/api/ops').status_code == 200

        db.session.delete(mentor)
        db.session.commit()

        assert client.get('/api/ops').status_code == 401

    def test_mentor_only_ops_are_refused_to_other_users(self, app, add_user):
        client = app.test_client()
        sign_in(client, add_user('Student', email='student@example.com'))

        assert call(client, 'list_parts').status_code == 200
        response = call(client, 'list_users')
        assert response.status_code == 403
        assert response.get_json()['code'] == 'denied'

    def test_user_ops_never_return_a_password(self, client, add_user):
        call(client, 'create_user', {'name': 'Pat', 'username': 'pat', 'password': 'long-enough'})

        text = call(client, 'list_users').get_data(as_text=True)
        assert 'pat' in text and 'password' not in text and 'long-enough' not in text

    def test_other_sites_are_not_invited_to_call_the_api(self, client):
        response = client.get('/api/ops', headers={'Origin': 'https://elsewhere.example'})
        assert 'Access-Control-Allow-Origin' not in response.headers
