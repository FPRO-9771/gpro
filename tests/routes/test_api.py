"""Tests for the op API: GET /api/ops and /api/ops/<name>.

Op behaviour is tested in tests/ops. These tests cover the HTTP adapter:
how input arrives, how output and errors are shaped, and file downloads.
"""
import io
import zipfile

import pytest

from web.ops import all_ops


def call(client, name, data=None):
    return client.post(f'/api/ops/{name}', json=data if data is not None else {})


class TestOpList:

    def test_lists_every_op_as_a_tool_definition(self, client):
        response = client.get('/api/ops')

        assert response.status_code == 200
        ops = response.get_json()['data']['ops']
        assert [o['name'] for o in ops] == [o.name for o in all_ops()]
        assert {'name', 'description', 'inputSchema', 'outputSchema', 'annotations'} <= set(ops[0])


class TestCallOp:

    def test_success_envelope(self, client, sample_project):
        response = call(client, 'get_project', {'project_id': sample_project.id})

        assert response.status_code == 200
        body = response.get_json()
        assert body['status'] == 'ok'
        assert body['data']['name'] == 'Test Project'

    def test_save_project(self, client, sample_project):
        response = call(client, 'update_project', {
            'project_id': sample_project.id,
            'name': 'API Updated Name',
            'operations': {
                'drill_holes': [{'id': 'new', 'type': 'single', 'x': 3.0, 'y': 3.0}],
                'circular_cuts': [],
                'hexagonal_cuts': [],
                'line_cuts': []
            }
        })

        assert response.status_code == 200
        data = response.get_json()['data']
        assert data['name'] == 'API Updated Name'
        assert 'modified_at' in data

    def test_preview_project(self, client, sample_project, machine_settings):
        response = call(client, 'preview_project', {'project_id': sample_project.id})

        assert response.status_code == 200
        assert response.get_json()['data']['svg'].startswith('<svg')

    def test_validate_project(self, client, sample_project, machine_settings):
        response = call(client, 'validate_project', {'project_id': sample_project.id})

        assert response.status_code == 200
        assert response.get_json()['data'] == {'valid': True, 'errors': [], 'warnings': []}

    def test_unknown_op_is_404(self, client):
        response = call(client, 'no_such_op')

        assert response.status_code == 404
        assert response.get_json()['code'] == 'not_found'

    def test_missing_record_is_404(self, client):
        response = call(client, 'get_project', {'project_id': 'nonexistent'})

        assert response.status_code == 404
        body = response.get_json()
        assert body['status'] == 'error'
        assert body['message'] == 'Project not found'

    def test_invalid_input_is_400_with_field_details(self, client, sample_project):
        response = call(client, 'update_project', {'project_id': sample_project.id, 'name': ''})

        assert response.status_code == 400
        body = response.get_json()
        assert body['code'] == 'invalid_input'
        assert body['details'][0]['field'] == 'name'
        assert 'name' in body['message']

    @pytest.mark.parametrize('kwargs', [{}, {'data': 'not json', 'content_type': 'application/json'}])
    def test_missing_or_broken_body_is_invalid_input(self, client, kwargs):
        response = client.post('/api/ops/get_project', **kwargs)

        assert response.status_code == 400
        assert response.get_json()['code'] == 'invalid_input'

    def test_conflict_is_409(self, client, sample_project):
        response = call(client, 'delete_material', {'material_id': sample_project.material_id})

        assert response.status_code == 409
        assert response.get_json()['code'] == 'conflict'


class TestGet:
    """Read and output ops can be called as plain links."""

    def test_read_op_with_query_string(self, client, sample_project):
        response = client.get(f'/api/ops/get_project?project_id={sample_project.id}')

        assert response.status_code == 200
        assert response.get_json()['data']['id'] == sample_project.id

    def test_query_string_values_are_coerced(self, client, sample_material, sample_tool):
        response = client.get(
            f'/api/ops/get_cutting_params?material_id={sample_material.id}&tool_id={sample_tool.id}'
        )

        assert response.status_code == 200
        assert response.get_json()['data']['feed_rate'] == 2.0

    @pytest.mark.parametrize('name', ['update_project', 'delete_project', 'create_tool'])
    def test_ops_that_change_data_refuse_get(self, client, sample_project, name):
        response = client.get(f'/api/ops/{name}?project_id={sample_project.id}')

        assert response.status_code == 405

    def test_unknown_op_is_404(self, client):
        assert client.get('/api/ops/no_such_op').status_code == 404


class TestDownload:

    def test_download_gcode(self, client, sample_project, machine_settings, general_settings):
        """The download op is delivered as a ZIP with main file and config."""
        response = client.get(f'/api/ops/download_gcode?project_id={sample_project.id}')

        assert response.status_code == 200
        assert response.content_type == 'application/zip'
        assert 'attachment' in response.headers.get('Content-Disposition', '')
        assert '.zip' in response.headers.get('Content-Disposition', '')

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

    def test_download_gcode_no_material(self, client, sample_tool):
        project = call(client, 'create_project', {
            'name': 'No Material', 'project_type': 'drill', 'drill_tool_id': sample_tool.id
        }).get_json()['data']

        response = client.get(f"/api/ops/download_gcode?project_id={project['id']}")

        assert response.status_code == 400
        assert 'material' in response.get_json()['message'].lower()

    def test_download_gcode_no_drill_tool(self, client, sample_material):
        project = call(client, 'create_project', {
            'name': 'No Tool', 'project_type': 'drill', 'material_id': sample_material.id
        }).get_json()['data']

        response = client.get(f"/api/ops/download_gcode?project_id={project['id']}")

        assert response.status_code == 400
        assert 'tool' in response.get_json()['message'].lower()

    def test_download_gcode_not_found(self, client):
        response = client.get('/api/ops/download_gcode?project_id=nonexistent')

        assert response.status_code == 404


class TestAuth:

    def test_ops_require_login_when_a_password_is_set(self, app):
        app.config['APP_PASSWORD'] = 'secret'
        client = app.test_client()

        assert client.get('/api/ops').status_code == 302
        assert client.post('/api/ops/list_projects', json={}).status_code == 302
