"""The machine on the site's pages: the switch, the CNC menu item, the CNC page."""
import pytest

from tests.conftest import sign_in
from web.services.machine_service import MachineService


@pytest.fixture
def student(app, add_user):
    client = app.test_client()
    sign_in(client, add_user('Sam', username='sam'))
    return client


class TestSwitchedOff:
    """A deploy changes nothing a student can see."""

    def test_no_menu_item_and_no_script(self, client, season):
        html = client.get('/').get_data(as_text=True)
        assert 'machine-nav' not in html
        assert 'js/machine/' not in html

    def test_no_cnc_page(self, client):
        assert client.get('/cnc/').status_code == 404


@pytest.mark.parametrize('level', ['status', 'on'])
class TestSwitchedOn:

    @pytest.fixture(autouse=True)
    def switched(self, app, level):
        MachineService.set_control(level)

    def test_the_menu_item_is_on_every_page(self, client, student, season):
        for visitor in (client, student):
            for address in ('/', '/settings/tools', '/cnc/'):
                html = visitor.get(address).get_data(as_text=True)
                assert 'id="machine-nav"' in html and 'href="/cnc/"' in html, address
                assert 'js/machine/status.js' in html and 'js/machine/nav.js' in html

    def test_the_cnc_page_is_read_only(self, student):
        response = student.get('/cnc/')
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert 'Controls are on the shop laptop. This view is read-only.' in html
        assert 'js/machine/page.js' in html
        assert 'Recent cuts' in html
        assert '<button' not in html.split('<main')[1].split('</main>')[0]

    def test_signed_out_there_is_no_page_and_no_menu_item(self, anon_client):
        assert anon_client.get('/cnc/').status_code == 302
        assert 'machine-nav' not in anon_client.get('/login').get_data(as_text=True)


class TestTheSwitchOnTheSettingsPage:

    def test_a_mentor_sees_it_and_turns_it(self, client):
        assert 'Machine Control' in client.get('/settings/general').get_data(as_text=True)
        response = client.post('/settings/general/machine-control', data={'control': 'status'})
        assert response.status_code == 302
        assert MachineService.control() == 'status'
        html = client.get('/settings/general').get_data(as_text=True)
        assert 'value="status" checked' in html

    def test_a_student_neither_sees_it_nor_turns_it(self, student):
        assert 'Machine Control' not in student.get('/settings/general').get_data(as_text=True)
        student.post('/settings/general/machine-control', data={'control': 'on'})
        assert MachineService.control() == 'off'

    def test_saving_the_other_settings_leaves_it_alone(self, client):
        MachineService.set_control('status')
        client.post('/settings/general/save', data={'safety_height': '0.6'})
        assert MachineService.control() == 'status'


class TestSetUpPage:

    def test_it_is_there_while_machine_control_is_off(self, student):
        response = student.get('/cnc/setup')
        html = response.get_data(as_text=True)
        assert response.status_code == 200
        assert 'This is the shop laptop' in html
        # Off, base.html loads no machine script: the page brings the agent's client itself
        assert html.count('js/machine/agent.js') == 1 and 'js/machine/setup.js' in html
        assert 'js/machine/nav.js' not in html and 'Open the CNC page' not in html

    def test_switched_on_it_leads_to_the_cnc_page(self, app, student):
        MachineService.set_control('status')
        html = student.get('/cnc/setup').get_data(as_text=True)
        assert html.count('js/machine/agent.js') == 1
        assert 'Open the CNC page' in html

    def test_the_install_line_is_the_agents_own_for_this_site(self, student):
        from machine.server.platform.macos import MacOS
        html = student.get('/cnc/setup').get_data(as_text=True)
        assert MacOS().install_line('http://localhost') in html
        assert 'curl -fsSL http://localhost/agent/uninstall.sh | sh' in html

    def test_the_machine_key_is_shown_to_anyone_signed_in(self, app, student, anon_client):
        app.config['MACHINE_KEY'] = 'the-machine-key'
        assert 'the-machine-key' in student.get('/cnc/setup').get_data(as_text=True)
        assert anon_client.get('/cnc/setup').status_code == 302

    def test_with_no_key_on_the_site_it_says_so(self, app, student):
        app.config['MACHINE_KEY'] = None
        assert 'The site has no machine key yet' in student.get('/cnc/setup').get_data(as_text=True)


class TestLastCutOnThePartScreen:

    def test_the_place_for_it_is_there_only_when_switched_on(self, app, client, sample_part):
        address = f'/parts/{sample_part.id}'
        assert 'data-machine-last-cut' not in client.get(address).get_data(as_text=True)
        MachineService.set_control('status')
        html = client.get(address).get_data(as_text=True)
        assert f'data-machine-last-cut="{sample_part.id}"' in html
