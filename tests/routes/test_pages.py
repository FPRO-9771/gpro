"""Tests for page routes (main, parts, settings)."""
import json

from web.extensions import db
from web.models import Category, Job, Material, OnshapeLink, Part, Project, Season, Tool
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService


class TestMainRoutes:
    """Tests for main blueprint routes."""

    def test_index_with_no_seasons_points_to_settings(self, client, app):
        response = client.get('/')
        assert response.status_code == 200
        assert b'No Seasons Yet' in response.data
        assert b'/settings/seasons' in response.data

    def test_index_with_no_projects(self, client, app, season):
        response = client.get('/')
        assert response.status_code == 200
        assert b'No projects in 2027 yet' in response.data
        assert b'New Project in 2027' in response.data

    def test_index_lists_the_projects_of_a_season(self, client, app, sample_part, project):
        ProjectService.create('Shop')
        html = client.get('/').get_data(as_text=True)
        assert html.index(f'href="/projects/{project.id}"') < html.index('Shop')
        assert '1 to cut' in html and 'Empty' in html

    def test_a_project_groups_parts_by_category(self, client, app, sample_job, add_part, project):
        add_part('Hood', category='Shooter')

        html = client.get(f'/projects/{project.id}').get_data(as_text=True).split('id="project-parts"')[1]

        assert html.index('Drivetrain') < html.index('Test Part') < html.index('Shooter') < html.index('Hood')
        assert '1 job' in html
        assert 'Test Aluminum 1/8&#34;' in html
        assert f'/parts/{sample_job.part_id}' in html
        assert f'/api/ops/download_part?part_id={sample_job.part_id}' in html

    def test_index_shows_only_the_selected_season(self, client, app, sample_part):
        other = SettingsService.create_season('2028')
        ProjectService.create('Next Year Bot', other.id)

        current = client.get('/').get_data(as_text=True).split('id="parts-page"')[1].split('id="partFormModal"')[0]
        assert 'Robot' in current and 'Next Year Bot' not in current

        chosen = client.get(f'/?season={other.id}').get_data(as_text=True)
        chosen = chosen.split('id="parts-page"')[1].split('id="partFormModal"')[0]
        assert 'Next Year Bot' in chosen and 'Robot' not in chosen

    def test_index_remembers_the_season_last_chosen(self, client, app, sample_part):
        other = SettingsService.create_season('2028')

        client.get(f'/?season={other.id}')

        assert 'No projects in 2028 yet' in client.get('/').get_data(as_text=True)

    def test_index_ignores_a_season_that_does_not_exist(self, client, app, sample_part):
        assert '1 to cut' in client.get('/?season=999').get_data(as_text=True)
        assert '1 to cut' in client.get('/?season=last').get_data(as_text=True)


class TestPartRoutes:
    """Tests for parts blueprint routes."""

    def test_part_page(self, client, app, sample_job):
        html = client.get(f'/parts/{sample_job.part_id}').get_data(as_text=True)

        assert 'Test Part' in html
        assert 'Drivetrain' in html and '2027' in html
        assert 'id="partTree"' in html and 'id="previewBox"' in html
        assert f'/api/ops/download_part?part_id={sample_job.part_id}' in html
        assert 'js/part-editor.js' in html

    def test_part_page_gives_the_editor_the_part_its_tools_and_material(
            self, client, app, sample_job, sample_end_mill):
        html = client.get(f'/parts/{sample_job.part_id}').get_data(as_text=True)
        data = json.loads(html.split('const PART_EDITOR_DATA = ')[1].split(';\n')[0])

        job = data['part']['jobs'][0]
        assert job['id'] == sample_job.id
        assert [(point['x'], point['y']) for point in job['operations'][0]['points']] == [
            (1.0, 1.0), (2.0, 2.0)]
        assert {tool['id'] for tool in data['tools']} == {sample_job.tool_id, sample_end_mill.id}
        assert data['material'] == {
            'id': 'test_aluminum_0125', 'display_name': 'Test Aluminum 1/8"', 'form': 'sheet'}

    def test_part_page_onshape_button(self, client, app, sample_part):
        """Upload if there is no link; a menu if there is; a warning if an upload stopped."""
        def page():
            return client.get(f'/parts/{sample_part.id}').data.decode()
        assert 'id="onshapeUpload"' in page() and 'onshapeUnlink' not in page()

        link = OnshapeLink(part_id=sample_part.id, document_id='doc', workspace_id='ws', linked_by='Sam')
        db.session.add(link)
        db.session.commit()
        assert 'An upload did not finish' in page() and 'id="onshapeUpload"' not in page()

        link.element_id, link.onshape_part_id = 'tab', 'JHD'
        db.session.commit()
        html = page()
        assert 'href="https://cad.onshape.com/documents/doc/w/ws/e/tab"' in html
        assert 'Uploaded by Sam' in html and 'id="onshapeUnlink"' in html

    def test_part_page_with_no_material(self, client, app, add_part):
        part = add_part('Bare')
        html = client.get(f'/parts/{part.id}').get_data(as_text=True)
        assert 'No material' in html
        assert '"material": null' in html

    def test_part_page_lists_the_parts_a_job_can_move_to(
            self, client, app, sample_part, add_part):
        add_part('Side Plate')
        html = client.get(f'/parts/{sample_part.id}').get_data(as_text=True)
        assert 'Drivetrain / Side Plate' in html

    def test_part_page_offers_every_seasons_projects_for_a_copy(self, client, app, sample_part):
        ProjectService.create('Next Year Bot', SettingsService.create_season('2028').id)
        html = client.get(f'/parts/{sample_part.id}').get_data(as_text=True)
        choices = html.split('id="duplicateProject"')[1].split('</select>')[0]
        assert choices.index('label="2028"') < choices.index('Next Year Bot') < choices.index('label="2027"')

    def test_part_page_not_found(self, client):
        assert client.get('/parts/nonexistent-uuid').status_code == 404

    def test_create_part(self, client, app, project, sample_material):
        response = client.post('/parts/create', data={
            'name': 'Form Created Part', 'category': 'Intake',
            'material_id': sample_material.id, 'project_id': project.id, 'working_length': '',
        })

        part = Part.query.filter_by(name='Form Created Part').first()
        assert response.status_code == 302
        assert response.headers['Location'].endswith(f'/parts/{part.id}')
        assert part.category.name == 'Intake'
        assert part.material_id == sample_material.id

    def test_create_part_with_a_problem_returns_to_the_list(self, client, app, season):
        response = client.post('/parts/create', data={'name': '', 'category': 'Intake'})

        assert response.status_code == 302
        assert response.headers['Location'] == '/'
        assert Part.query.count() == 0

    def test_update_part(self, client, app, sample_part):
        response = client.post(f'/parts/{sample_part.id}/update', data={
            'name': 'Renamed', 'category': 'Shooter', 'material_id': '', 'working_length': '',
        })

        assert response.status_code == 302
        part = Part.query.get(sample_part.id)
        assert (part.name, part.category.name, part.material_id) == ('Renamed', 'Shooter', None)

    def test_duplicate_part_opens_the_copy(self, client, app, sample_job):
        response = client.post(f'/parts/{sample_job.part_id}/duplicate')

        copy = Part.query.filter(Part.name.like('%Copy%')).first()
        assert response.headers['Location'].endswith(f'/parts/{copy.id}')
        assert len(copy.jobs) == 1

    def test_duplicate_part_into_another_project(self, client, app, sample_part):
        shop = ProjectService.create('Shop')

        client.post(f'/parts/{sample_part.id}/duplicate', data={'project_id': shop.id})

        assert Part.query.filter_by(project_id=shop.id).count() == 1

    def test_delete_part(self, client, app, sample_part, project):
        response = client.post(f'/parts/{sample_part.id}/delete')

        assert response.headers['Location'] == f'/projects/{project.id}'
        assert Part.query.get(sample_part.id) is None

    def test_create_job(self, client, app, sample_part, sample_end_mill):
        response = client.post(f'/parts/{sample_part.id}/jobs/create', data={
            'name': '', 'job_type': 'cut', 'tool_id': sample_end_mill.id})

        assert response.headers['Location'].endswith(f'/parts/{sample_part.id}')
        job = Job.query.filter_by(part_id=sample_part.id).one()
        assert (job.name, job.job_type, job.tool_id) == ('Cut', 'cut', sample_end_mill.id)


class TestProjectRoutes:

    def test_create_opens_it(self, client, app, season):
        response = client.post('/projects/create', data={'name': 'Shop', 'season_id': season.id})
        project = Project.query.one()
        assert response.headers['Location'] == f'/projects/{project.id}'
        assert b'No parts in Shop yet' in client.get(f'/projects/{project.id}').data

    def test_rename_and_move_to_another_season(self, client, app, project):
        other = SettingsService.create_season('2028')
        client.post(f'/projects/{project.id}/update', data={'name': 'SVP'})
        client.post(f'/projects/{project.id}/update', data={'season_id': other.id})
        assert (project.name, project.season.name) == ('SVP', '2028')

    def test_delete_only_when_empty(self, client, app, sample_part, project):
        client.post(f'/projects/{project.id}/delete')
        assert Project.query.count() == 1
        client.post(f'/parts/{sample_part.id}/delete')
        client.post(f'/projects/{project.id}/delete')
        assert Project.query.count() == 0

    def test_move_the_ticked_parts(self, client, app, sample_part, add_part, project):
        stays, shop = add_part('Hood'), ProjectService.create('Shop')
        html = client.get(f'/projects/{project.id}').get_data(as_text=True)
        assert f'form="move-form" name="part" value="{sample_part.id}"' in html
        client.post(f'/projects/{project.id}/move', data={
            'part': [sample_part.id], 'project_id': shop.id, 'category': ''})
        assert (sample_part.project_id, stays.project_id) == (shop.id, project.id)

    def test_not_found(self, client, app, season):
        assert client.get('/projects/999').status_code == 404


class TestSeasonSettingsRoutes:
    """Tests for the seasons and categories settings page."""

    def test_seasons_page(self, client, app, season, category):
        html = client.get('/settings/seasons').get_data(as_text=True)
        assert '2027' in html and 'Current' in html
        assert 'value="Drivetrain"' in html

    def test_create_season(self, client, app, season):
        client.post('/settings/seasons/create', data={'name': '2028'})
        assert [s.name for s in Season.query.order_by(Season.name)] == ['2027', '2028']

    def test_set_current_season(self, client, app, season):
        other = SettingsService.create_season('2028')

        client.post(f'/settings/seasons/{other.id}/current')

        assert SettingsService.get_current_season().id == other.id

    def test_rename_category(self, client, app, category):
        client.post(f'/settings/categories/{category.id}/rename', data={'name': 'Drive Base'})
        assert Category.query.get(category.id).name == 'Drive Base'


class TestSettingsRoutes:
    """Tests for settings blueprint routes."""

    def test_materials_page(self, client, app, sample_material):
        """Test materials list page loads."""
        response = client.get('/settings/materials')
        assert response.status_code == 200
        assert b'Materials' in response.data
        assert b'Test Aluminum' in response.data

    def test_create_material(self, client, app):
        """Test creating a material via form."""
        response = client.post('/settings/materials/create', data={
            'id': 'new_test_material',
            'display_name': 'New Test Material',
            'base_material': 'aluminum',
            'form': 'sheet',
            'thickness': '0.25'
        }, follow_redirects=False)

        assert response.status_code == 302

        with app.app_context():
            material = Material.query.get('new_test_material')
            assert material is not None
            assert material.thickness == 0.25

    def test_compare_materials_page(self, client, app, sample_material, sample_tool):
        """Test compare page loads with the cutting parameter table embedded."""
        response = client.get('/settings/materials/compare')
        assert response.status_code == 200
        assert b'Compare Materials' in response.data
        assert b'CUTTING_PARAMS_TABLE' in response.data
        assert b'Test Aluminum' in response.data

    def test_edit_material_page_lists_each_tool_types_parameters(
            self, client, app, sample_material, sample_tool, sample_end_mill):
        """Test the cutting parameter grid has an input per tool and parameter."""
        response = client.get(f'/settings/materials/{sample_material.id}/edit')
        assert b'name="drill_0.125_pecking_depth"' in response.data
        assert b'name="end_mill_1flute_0.125_pass_depth"' in response.data
        assert b'Pecking Depth (in)' in response.data
        assert b'No double flute end mills configured' in response.data

    def test_edit_material_page(self, client, app, sample_material):
        """Test material edit page loads."""
        response = client.get(f'/settings/materials/{sample_material.id}/edit')
        assert response.status_code == 200
        assert b'Test Aluminum' in response.data

    def test_update_material(self, client, app, sample_material):
        """Test updating a material."""
        response = client.post(f'/settings/materials/{sample_material.id}/update', data={
            'display_name': 'Updated Material Name',
            'base_material': 'aluminum',
            'form': 'sheet',
            'thickness': '0.5'
        }, follow_redirects=False)

        assert response.status_code == 302

        with app.app_context():
            material = Material.query.get(sample_material.id)
            assert material.display_name == 'Updated Material Name'
            assert material.thickness == 0.5

    def test_update_material_saves_cutting_parameters(self, client, app, sample_material):
        """Test the cutting parameter grid is read into gcode_standards."""
        client.post(f'/settings/materials/{sample_material.id}/update', data={
            'display_name': 'Test Aluminum 1/8"',
            'base_material': 'aluminum',
            'form': 'sheet',
            'thickness': '0.125',
            'end_mill_2flute_0.25_spindle_speed': '9000',
            'end_mill_2flute_0.25_feed_rate': '57.5',
            'end_mill_2flute_0.25_plunge_rate': '10',
            'end_mill_2flute_0.25_pass_depth': '0.0925',
            'drill_0.125_feed_rate': '',
        })

        with app.app_context():
            standards = Material.query.get(sample_material.id).gcode_standards
            assert standards == {'end_mill_2flute': {'0.25': {
                'spindle_speed': 9000, 'feed_rate': 57.5, 'plunge_rate': 10.0, 'pass_depth': 0.0925}}}

    def test_delete_material(self, client, app, sample_material):
        """Test deleting a material."""
        response = client.post(f'/settings/materials/{sample_material.id}/delete', follow_redirects=False)
        assert response.status_code == 302

        with app.app_context():
            material = Material.query.get(sample_material.id)
            assert material is None

    def test_machine_settings_page(self, client, app, machine_settings):
        """Test machine settings page loads."""
        response = client.get('/settings/machine')
        assert response.status_code == 200
        assert b'Machine' in response.data
        assert b'Test CNC' in response.data

    def test_save_machine_settings(self, client, app, machine_settings):
        """Test saving machine settings."""
        response = client.post('/settings/machine/save', data={
            'name': 'Updated CNC Name',
            'max_x': '20.0',
            'max_y': '20.0',
            'units': 'inches',
            'controller_type': 'mach3',
            'supports_loops': 'on'
        }, follow_redirects=False)

        assert response.status_code == 302

        with app.app_context():
            from web.services.settings_service import SettingsService
            settings = SettingsService.get_machine_settings()
            assert settings.name == 'Updated CNC Name'
            assert settings.max_x == 20.0

    def test_general_settings_page(self, client, app, general_settings):
        """Test general settings page loads."""
        response = client.get('/settings/general')
        assert response.status_code == 200
        assert b'General' in response.data

    def test_save_general_settings(self, client, app, general_settings):
        """Test saving general settings."""
        response = client.post('/settings/general/save', data={
            'safety_height': '1.0',
            'travel_height': '0.3',
            'spindle_warmup_seconds': '5'
        }, follow_redirects=False)

        assert response.status_code == 302

        with app.app_context():
            from web.services.settings_service import SettingsService
            settings = SettingsService.get_general_settings()
            assert settings.safety_height == 1.0
            assert settings.spindle_warmup_seconds == 5

    def test_tools_page(self, client, app, sample_tool):
        """Test tools list page loads."""
        response = client.get('/settings/tools')
        assert response.status_code == 200
        assert b'Tools' in response.data
        assert b'drill' in response.data.lower()

    def test_create_tool(self, client, app):
        """Test creating a tool via form."""
        response = client.post('/settings/tools/create', data={
            'tool_type': 'end_mill_2flute',
            'size': '0.25',
            'size_unit': 'in',
            'description': 'Test end mill'
        }, follow_redirects=False)

        assert response.status_code == 302

        with app.app_context():
            tool = Tool.query.filter_by(tool_type='end_mill_2flute', size=0.25).first()
            assert tool is not None

    def test_delete_tool(self, client, app, sample_tool):
        """Test deleting a tool."""
        with app.app_context():
            tool_id = sample_tool.id

        response = client.post(f'/settings/tools/{tool_id}/delete', follow_redirects=False)
        assert response.status_code == 302

        with app.app_context():
            tool = Tool.query.get(tool_id)
            assert tool is None


def test_the_part_screen_says_how_a_tube_lies(client, sample_tube_job, sample_job):
    url = f'/parts/{sample_tube_job.part_id}'
    assert b'away from' in client.get(url).data

    client.post(f'{url}/update', data={
        'name': 'Rail', 'category': 'Shooter', 'material_id': 'test_tube_2x1',
        'working_length': '24', 'tube_axis': 'x'})

    page = client.get(url).data
    assert b'lies along X' in page and b'away from' not in page
    assert b'id="tubeSetup"' not in client.get(f'/parts/{sample_job.part_id}').data
