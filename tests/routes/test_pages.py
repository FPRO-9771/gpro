"""Tests for page routes (main, parts, settings)."""
import pytest

from tests import factories as f
from web.models import Category, Job, Material, Part, Season, Tool
from web.services.settings_service import SettingsService


class TestMainRoutes:
    """Tests for main blueprint routes."""

    def test_index_with_no_seasons_points_to_settings(self, client, app):
        response = client.get('/')
        assert response.status_code == 200
        assert b'No Seasons Yet' in response.data
        assert b'/settings/seasons' in response.data

    def test_index_with_no_parts(self, client, app, season):
        response = client.get('/')
        assert response.status_code == 200
        assert b'No parts in 2027 yet' in response.data
        assert b'New Part in 2027' in response.data

    def test_index_groups_parts_by_category(self, client, app, sample_job, add_part):
        add_part('Hood', category='Shooter')

        html = client.get('/').get_data(as_text=True)

        assert html.index('Drivetrain') < html.index('Test Part') < html.index('Shooter') < html.index('Hood')
        assert '1 job' in html
        assert 'Test Aluminum 1/8&#34;' in html
        assert f'/parts/{sample_job.part_id}' in html
        assert f'/api/ops/download_part?part_id={sample_job.part_id}' in html

    def test_index_shows_only_the_selected_season(self, client, app, sample_part):
        other = SettingsService.create_season('2028')
        client.post('/parts/create', data={
            'name': 'Next Year Part', 'category': 'Climber', 'season_id': other.id})

        current = client.get('/').get_data(as_text=True)
        assert 'Test Part' in current and 'Next Year Part' not in current

        chosen = client.get(f'/?season={other.id}').get_data(as_text=True)
        assert 'Next Year Part' in chosen and 'Test Part' not in chosen

    def test_index_remembers_the_season_last_chosen(self, client, app, sample_part):
        other = SettingsService.create_season('2028')

        client.get(f'/?season={other.id}')

        assert 'No parts in 2028 yet' in client.get('/').get_data(as_text=True)

    def test_index_ignores_a_season_that_does_not_exist(self, client, app, sample_part):
        assert 'Test Part' in client.get('/?season=999').get_data(as_text=True)
        assert 'Test Part' in client.get('/?season=last').get_data(as_text=True)

    def test_login_page(self, client):
        """Test login page loads."""
        response = client.get('/login')
        assert response.status_code == 200
        assert b'password' in response.data.lower()

    def test_logout(self, client):
        """Test logout redirects to login."""
        response = client.get('/logout', follow_redirects=False)
        assert response.status_code == 302
        assert '/login' in response.headers['Location']


class TestPartRoutes:
    """Tests for parts blueprint routes."""

    def test_part_page(self, client, app, sample_job):
        html = client.get(f'/parts/{sample_job.part_id}').get_data(as_text=True)

        assert 'Test Part' in html
        assert 'Drivetrain' in html and '2027' in html
        assert f'data-job-id="{sample_job.id}"' in html
        assert '1/8&#34; test drill' in html
        assert '2 points' in html
        assert f'/api/ops/download_gcode?job_id={sample_job.id}' in html

    def test_part_page_with_no_jobs(self, client, app, sample_part):
        response = client.get(f'/parts/{sample_part.id}')
        assert response.status_code == 200
        assert b'No jobs yet' in response.data

    def test_part_page_describes_each_kind_of_operation(
            self, client, app, sample_part, add_job, sample_end_mill):
        add_job(sample_part, 'Cut', 'cut', sample_end_mill, [
            f.circle(1.125, f.single(2, 2), f.single(4, 2), label='Bearing bores'),
            f.hexagon(0.5, f.single(1, 1), compensation='none'),
            f.line(f.straight(0, 0), f.straight(1, 0), compensation='exterior',
                   pattern={'axis': 'y+', 'spacing': 1, 'count': 3}),
        ])

        html = ' '.join(client.get(f'/parts/{sample_part.id}').get_data(as_text=True).split())

        assert '<strong>Bearing bores</strong> · ⌀1.125 interior · 2 points' in html
        assert '0.5 across flats, none · 1 point' in html
        assert 'exterior · 2 points · repeated 3 times' in html

    def test_part_page_offers_the_current_season_for_a_copy(self, client, app, sample_part):
        other = SettingsService.create_season('2028')
        assert b'Duplicate into' not in client.get(f'/parts/{sample_part.id}').data

        SettingsService.set_current_season(other.id)

        assert b'Duplicate into 2028' in client.get(f'/parts/{sample_part.id}').data

    def test_part_page_not_found(self, client):
        assert client.get('/parts/nonexistent-uuid').status_code == 404

    def test_create_part(self, client, app, season, sample_material):
        response = client.post('/parts/create', data={
            'name': 'Form Created Part', 'category': 'Intake',
            'material_id': sample_material.id, 'season_id': season.id, 'working_length': '',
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

    def test_duplicate_part_into_another_season(self, client, app, sample_part):
        other = SettingsService.create_season('2028')

        client.post(f'/parts/{sample_part.id}/duplicate', data={'season_id': other.id})

        assert Part.query.filter_by(season_id=other.id).count() == 1

    def test_delete_part(self, client, app, sample_part):
        response = client.post(f'/parts/{sample_part.id}/delete')

        assert response.headers['Location'] == '/'
        assert Part.query.get(sample_part.id) is None

    def test_create_job(self, client, app, sample_part, sample_end_mill):
        response = client.post(f'/parts/{sample_part.id}/jobs/create', data={
            'name': '', 'job_type': 'cut', 'tool_id': sample_end_mill.id})

        assert response.headers['Location'].endswith(f'/parts/{sample_part.id}')
        job = Job.query.filter_by(part_id=sample_part.id).one()
        assert (job.name, job.job_type, job.tool_id) == ('Cut', 'cut', sample_end_mill.id)

    def test_duplicate_job(self, client, app, sample_job):
        client.post(f'/parts/{sample_job.part_id}/jobs/create',
                    data={'copy_from_job_id': sample_job.id})

        names = [job.name for job in Part.query.get(sample_job.part_id).jobs]
        assert names == ['Drill', 'Drill (Copy)']

    def test_update_job(self, client, app, sample_job):
        client.post(f'/parts/{sample_job.part_id}/jobs/{sample_job.id}/update',
                    data={'name': 'Mounting Holes', 'tool_id': ''})

        job = Job.query.get(sample_job.id)
        assert (job.name, job.tool_id) == ('Mounting Holes', None)
        assert len(job.operations[0]['points']) == 2

    def test_move_job_opens_the_part_it_went_to(self, client, app, sample_job, sample_cut_job):
        response = client.post(f'/parts/{sample_job.part_id}/jobs/{sample_job.id}/move',
                               data={'part_id': sample_cut_job.part_id})

        assert response.headers['Location'].endswith(f'/parts/{sample_cut_job.part_id}')
        assert [job.name for job in Part.query.get(sample_cut_job.part_id).jobs] == ['Cut', 'Drill']

    def test_delete_job(self, client, app, sample_job):
        part_id, job_id = sample_job.part_id, sample_job.id

        response = client.post(f'/parts/{part_id}/jobs/{job_id}/delete')

        assert response.headers['Location'].endswith(f'/parts/{part_id}')
        assert Job.query.get(job_id) is None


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


class TestAuthenticationRequired:
    """Tests for authentication when APP_PASSWORD is set."""

    def test_protected_routes_with_password(self, app):
        """Test that routes require auth when password is configured."""
        # Create app with password
        app.config['APP_PASSWORD'] = 'test-password'

        with app.test_client() as client:
            # Index should redirect to login
            response = client.get('/', follow_redirects=False)
            assert response.status_code == 302
            assert '/login' in response.headers['Location']

    def test_login_with_correct_password(self, app):
        """Test login with correct password."""
        app.config['APP_PASSWORD'] = 'test-password'

        with app.test_client() as client:
            response = client.post('/login', data={
                'password': 'test-password'
            }, follow_redirects=False)
            assert response.status_code == 302
            assert '/login' not in response.headers['Location']

    def test_login_with_wrong_password(self, app):
        """Test login with incorrect password stays on login page."""
        app.config['APP_PASSWORD'] = 'test-password'

        with app.test_client() as client:
            response = client.post('/login', data={
                'password': 'wrong-password'
            })
            assert response.status_code == 200
            assert b'password' in response.data.lower()
