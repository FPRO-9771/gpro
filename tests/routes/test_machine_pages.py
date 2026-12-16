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

    def test_the_controls_are_in_the_page_hidden_and_say_how_far_the_switch_goes(
            self, student, level):
        """They show only in a browser marked as the shop laptop's, whose script
        unhides them once its agent answers. No other browser's script looks."""
        html = student.get('/cnc/').get_data(as_text=True)
        assert f'<div id="machine-live" data-control="{level}" data-mentor="no" hidden>' in html
        assert 'js/machine/controls.js' in html
        # The one place that knows the agent's address is the script, never the page
        assert 'localhost:8765' not in html

    def test_the_console_and_saving_the_boards_settings_are_a_mentors(self, student, client):
        for visitor, shown in ((student, False), (client, True)):
            html = visitor.get('/cnc/').get_data(as_text=True)
            assert ('id="pane-console"' in html) is shown
            assert ('data-do="save-settings"' in html) is shown
            assert 'data-do="read-settings"' in html and 'data-do="stop"' in html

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


class TestTheScripts:
    """What can be held without a browser: the rules the scripts must keep."""

    def test_only_the_agents_client_knows_its_address(self):
        from pathlib import Path
        scripts = Path(__file__).resolve().parents[2] / 'static' / 'js'
        knowing = [path.name for path in scripts.rglob('*.js') if 'localhost' in path.read_text()]
        assert knowing == ['agent.js']

    def test_every_action_the_screen_asks_for_is_an_op_of_the_agent(self):
        import re
        from pathlib import Path
        from machine.fake import FakeMachine, ManualClock
        from machine.server.agent import Agent
        from machine.server.settings import new_settings

        root = Path(__file__).resolve().parents[2]
        script = (root / 'static/js/machine/controls.js').read_text() \
            + (root / 'static/js/machine/agent.js').read_text() \
            + (root / 'static/js/machine/status.js').read_text()
        page = (root / 'templates/machine/cnc.html').read_text()
        asked = set(re.findall(r"Agent\.op\('([a-z_]+)'", script)) \
            | set(re.findall(r"this\.act\('([a-z_]+)'", script)) \
            | {f'machine_{action}' for action in re.findall(r'data-action="([a-z_]+)"', page)} \
            | {f'machine_{action}' for action in re.findall(r"\['([a-z_]+)', '[A-Z][a-z]+'\]", script)}
        fake = FakeMachine(clock=ManualClock())
        try:
            known = {op.name for op in Agent(fake, new_settings()).registry.all_ops()}
        finally:
            fake.close()
        assert len(asked) > 12
        assert asked <= known, asked - known


class TestTheProbesSettings:

    def test_a_mentor_sets_them_and_saving_the_machine_leaves_them_alone(self, client, machine_settings):
        assert 'Puck Height' in client.get('/settings/machine').get_data(as_text=True)
        client.post('/settings/machine/probe', data={'probe_height': '0.7625',
                                                     'probe_max_travel': '1.5'})
        client.post('/settings/machine/save', data={'name': 'OMIO', 'max_x': '22'})
        assert 'value="0.7625"' in client.get('/settings/machine').get_data(as_text=True)

    def test_a_student_neither_sees_nor_changes_them(self, student, machine_settings):
        assert 'Puck Height' not in student.get('/settings/machine').get_data(as_text=True)
        student.post('/settings/machine/probe', data={'probe_height': '0.1'})
        assert machine_settings.probe_height is None
