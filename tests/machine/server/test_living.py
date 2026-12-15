"""Living on the laptop: kept running, kept awake, updates, diagnostics.

The system's own commands are never run here: the macOS file is handed
stand-ins and the test reads what it would have run.
"""
import os
from pathlib import Path
import plistlib
from types import SimpleNamespace
from typing import Callable, List

import pytest

from machine.contract import State
from machine.server import service
from machine.server.api import LocalApi
from machine.server.awake import KeepAwake
from machine.server.platform import Platform, PlatformError, ServiceState
from machine.server.platform.macos import FOLDER, LABEL, MacOS
from machine.server import settings as agent_settings
from machine.server.updates import UpdateCheck
from tests.machine.helpers import LONG
from tests.machine.server.conftest import SITE
from tests.machine.server.test_ops import as_input


class Launchd:
    """Stands in for ``launchctl``: remembers what is loaded."""

    def __init__(self, refuse_loads: int = 0):
        self.loaded = False
        self.calls: List[List[str]] = []
        self.refuse_loads = refuse_loads

    def run(self, command, **kwargs):
        self.calls.append(command)
        assert command[0] == 'launchctl'
        verb, code = command[1], 0
        if verb == 'bootstrap':
            if self.refuse_loads:
                self.refuse_loads -= 1
                code = 5
            else:
                self.loaded = True
        elif verb == 'bootout':
            code = 0 if self.loaded else 3
            self.loaded = False
        elif verb == 'print':
            code = 0 if self.loaded else 113
        return SimpleNamespace(returncode=code, stdout='', stderr='Input/output error')


@pytest.fixture
def launchd():
    return Launchd()


@pytest.fixture
def mac(tmp_path, launchd):
    return MacOS(home=tmp_path, run=launchd.run, sleep=lambda seconds: None)


COMMAND = ['/agent/current/.venv/bin/python', '-m', 'machine.server']


class TestMacOSKeepsItRunning:

    def test_everything_is_in_the_users_own_folders(self, mac, tmp_path):
        for path in (mac.config_dir(), mac.log_dir(), mac.plist):
            assert tmp_path in path.parents
        assert mac.config_dir().name == FOLDER

    def test_not_installed(self, mac):
        assert mac.service_state() == ServiceState.NOT_INSTALLED
        for action in (mac.stop_service, mac.start_service):
            with pytest.raises(PlatformError):
                action()

    def test_installing_starts_it_now_at_login_and_after_a_crash(self, mac, launchd):
        mac.install_service(COMMAND, Path('/agent/current'))
        plist = plistlib.loads(mac.plist.read_bytes())
        assert plist['Label'] == LABEL
        assert plist['ProgramArguments'] == COMMAND
        assert plist['WorkingDirectory'] == '/agent/current'
        assert plist['RunAtLoad'] is True and plist['KeepAlive'] is True
        assert plist['ExitTimeOut'] >= 20     # time to stop the machine when told to end
        assert Path(plist['StandardErrorPath']).parent == mac.log_dir()
        assert mac.log_dir().is_dir()
        assert launchd.calls[-1] == ['launchctl', 'bootstrap', f'gui/{os.getuid()}',
                                     str(mac.plist)]
        assert mac.service_state() == ServiceState.RUNNING

    def test_installing_again_replaces_what_was_running(self, mac, launchd):
        mac.install_service(COMMAND, Path('/agent/current'))
        launchd.calls.clear()
        mac.install_service(['/other/python', '-m', 'machine.server'], Path('/other'))
        assert [call[1] for call in launchd.calls] == ['bootout', 'bootstrap']
        assert plistlib.loads(mac.plist.read_bytes())['WorkingDirectory'] == '/other'

    def test_stop_stays_stopped_and_start_runs_it_again(self, mac, launchd):
        mac.install_service(COMMAND, Path('/agent/current'))
        mac.stop_service()
        assert mac.service_state() == ServiceState.STOPPED
        assert mac.plist.exists()
        mac.start_service()
        assert mac.service_state() == ServiceState.RUNNING

    def test_starting_what_is_running_does_nothing(self, mac, launchd):
        mac.install_service(COMMAND, Path('/agent/current'))
        launchd.calls.clear()
        mac.start_service()
        assert [call[1] for call in launchd.calls] == ['print']

    def test_loading_too_soon_after_unloading_is_tried_again(self, tmp_path):
        launchd = Launchd(refuse_loads=3)
        mac = MacOS(home=tmp_path, run=launchd.run, sleep=lambda seconds: None)
        mac.install_service(COMMAND, Path('/agent/current'))
        assert mac.service_state() == ServiceState.RUNNING

    def test_a_system_that_never_loads_it_says_so(self, tmp_path):
        launchd = Launchd(refuse_loads=1000)
        mac = MacOS(home=tmp_path, run=launchd.run, sleep=lambda seconds: None)
        with pytest.raises(PlatformError, match='Input/output error'):
            mac.install_service(COMMAND, Path('/agent/current'))


class TestMacOSKeepsAwake:

    def test_for_no_longer_than_this_process_lives(self, tmp_path):
        started = []

        def popen(command):
            started.append(command)
            return SimpleNamespace(terminate=lambda: started.append('let go'))

        release = MacOS(home=tmp_path, popen=popen).keep_awake()
        assert started == [['caffeinate', '-dims', '-w', str(os.getpid())]]
        release()
        assert started[-1] == 'let go'

    def test_the_install_line(self, tmp_path):
        assert (MacOS(home=tmp_path).install_line('https://cnc.fpro.team/')
                == 'curl -fsSL https://cnc.fpro.team/agent/install.sh | sh')


class Holds:
    """Stands in for the platform's ``keep_awake``."""

    def __init__(self, fails: bool = False):
        self.held = 0
        self.asked = 0
        self.fails = fails

    def __call__(self) -> Callable[[], None]:
        self.asked += 1
        if self.fails:
            raise OSError('no such command')
        self.held += 1
        return self._release

    def _release(self) -> None:
        self.held -= 1


class TestAwakeWhileAProgramRuns:

    def test_not_while_the_machine_is_still_or_jogging(self, ready):
        holds = Holds()
        awake = KeepAwake(ready.fake, holds).start()
        ready.run('machine_jog', {'axis': 'x', 'distance': 1, 'speed': 60})
        assert ready.status().state == State.MOVING
        assert not awake.holding and holds.asked == 0
        awake.close()

    def test_from_the_start_of_a_program_through_a_pause_to_its_end(self, ready):
        holds = Holds()
        awake = KeepAwake(ready.fake, holds).start()
        ready.run('machine_run_program', as_input(LONG))
        assert awake.holding and holds.held == 1
        ready.after(1.0)
        ready.run('machine_pause')
        ready.after(5.0)
        assert ready.status().state == State.PAUSED
        assert holds.held == 1 and holds.asked == 1
        ready.run('machine_stop')
        ready.settle()
        assert not awake.holding and holds.held == 0

    def test_an_agent_started_in_the_middle_of_a_program(self, ready):
        ready.run('machine_run_program', as_input(LONG))
        holds = Holds()
        awake = KeepAwake(ready.fake, holds).start()
        assert holds.held == 1
        awake.close()
        assert holds.held == 0

    def test_a_system_that_cannot_keep_awake_holds_nothing_up(self, ready):
        awake = KeepAwake(ready.fake, Holds(fails=True)).start()
        assert ready.run('machine_run_program', as_input(LONG)).state == State.RUNNING
        assert not awake.holding
        awake.close()


class TestToldToEnd:
    """Logging out, shutting down: the agent is told to end, and has a moment."""

    def test_a_running_program_is_stopped_and_the_spindle_turned_off(self, ready):
        ready.run('machine_run_program', as_input(LONG))
        ready.after(1.0)
        assert ready.status().spindle.on
        assert ready.agent.bring_to_rest() is True
        status = ready.settle()
        assert status.state not in (State.RUNNING, State.MOVING, State.PAUSED)
        assert status.spindle.on is False

    def test_so_is_a_paused_one_and_a_jog(self, make_desk):
        from machine.rig import Situation
        paused = make_desk(Situation(homed=True, work_zero_set=True))
        paused.run('machine_run_program', as_input(LONG))
        paused.after(1.0)
        paused.run('machine_pause')
        paused.after(1.0)
        assert paused.agent.bring_to_rest() is True
        assert paused.settle().spindle.on is False
        jogging = make_desk(Situation(homed=True))
        jogging.run('machine_jog', {'axis': 'x', 'distance': 5, 'speed': 60})
        assert jogging.agent.bring_to_rest() is True
        assert jogging.settle().state == State.READY

    def test_a_spindle_left_turning_is_turned_off(self, ready):
        ready.run('machine_spindle_on', {'rpm': 10000})
        assert ready.agent.bring_to_rest() is True
        assert ready.status().spindle.on is False

    def test_a_still_machine_is_left_alone(self, ready):
        before = ready.status()
        assert ready.agent.bring_to_rest() is False
        assert ready.status() == before

    def test_a_machine_that_is_gone_does_not_keep_the_agent_from_ending(self, ready):
        ready.run('machine_run_program', as_input(LONG))
        ready.fake.drop_link()
        ready.agent.bring_to_rest()


class TestFoundBusy:
    """An agent that died in the middle of a cut and was started again, or a
    connection that dropped and came back: what the machine is found doing is
    nothing this agent asked for, and cannot be carried on."""

    def test_a_machine_found_moving_when_the_agent_starts_is_stopped(self, make_desk):
        from machine.rig import Situation
        desk = make_desk(Situation(moving=True))    # ten inches along X, just begun
        start = desk.status().position['x']
        desk.agent.settle_found(5)
        status = desk.settle()
        assert status.state == State.READY
        assert status.position['x'] < start + 1, 'it went on to the end of the move'
        assert desk.after(30.0).position == status.position

    def test_a_machine_found_still_is_left_alone(self, ready):
        ready.agent.settle_found(5)
        assert ready.agent._rescue is None
        assert ready.status().state == State.READY

    def test_what_the_agent_itself_started_is_not_stopped(self, ready):
        ready.run('machine_run_program', as_input(LONG))
        ready.after(2.0)
        ready.agent.settle_found(5)
        assert ready.status().state == State.RUNNING

    def test_a_connection_that_comes_back_to_a_still_machine(self, ready):
        ready.fake.drop_link()
        ready.fake.restore_link()
        ready.agent.settle_found(5)
        assert ready.agent._rescue is None and ready.status().state == State.READY


class TestUpdateAvailable:

    def events(self, desk):
        return desk.agent.hub.open()

    def test_a_checkout_is_never_out_of_date(self, desk):
        UpdateCheck(desk.agent, fetch=lambda: 'abc123').step()
        info = desk.run('get_agent_info')
        assert (info.latest_version, info.update_available) == ('abc123', False)

    def test_an_installed_agent_with_the_sites_version_is_up_to_date(self, desk):
        desk.agent.version = 'abc123'
        UpdateCheck(desk.agent, fetch=lambda: 'abc123').step()
        assert desk.run('get_agent_info').update_available is False

    def test_the_site_has_another_version(self, desk):
        desk.agent.version = 'abc123'
        mailbox = desk.agent.hub.open()
        mailbox.take(0)
        UpdateCheck(desk.agent, fetch=lambda: 'def456').step()
        info = desk.run('get_agent_info')
        assert (info.latest_version, info.update_available) == ('def456', True)
        assert '"update_available": true' in mailbox.take(0)['agent']    # pages are told

    def test_no_answer_changes_nothing(self, desk):
        desk.agent.version = 'abc123'
        UpdateCheck(desk.agent, fetch=lambda: 'def456').step()

        def no_internet():
            raise OSError('no route')

        UpdateCheck(desk.agent, fetch=no_internet).step()
        assert desk.run('get_agent_info').update_available is True

    def test_before_the_site_has_been_asked(self, desk):
        desk.agent.version = 'abc123'
        info = desk.run('get_agent_info')
        assert (info.latest_version, info.update_available) == (None, False)


class TestCopyDiagnostics:

    def test_who_the_agent_is_the_status_the_log_and_the_board(self, ready):
        import logging
        logger = logging.getLogger('test.diagnostics')
        logger.addHandler(ready.agent.recent_log)
        logger.warning('Something worth knowing')
        ready.run('machine_jog', {'axis': 'x', 'distance': 1, 'speed': 60})
        found = ready.run('get_diagnostics', tab=None)
        assert found.info.agent.agent_id == ready.settings.agent_id
        assert found.status.state == State.MOVING
        assert any('WARNING Something worth knowing' in line for line in found.log)
        assert found.board_log == ready.fake.board_log() and found.board_log

    def test_never_the_machine_key(self, ready):
        assert ready.settings.machine_key
        assert ready.settings.machine_key not in ready.run('get_diagnostics').model_dump_json()

    def test_only_the_newest_lines_are_kept(self):
        import logging
        from machine.server.diagnostics import RecentLog
        recent = RecentLog(kept=3)
        for number in range(5):
            recent.emit(logging.LogRecord('x', logging.INFO, '', 0, f'line {number}', None, None))
        assert [line.split()[-1] for line in recent.lines()] == ['2', '3', '4']

    def test_with_the_machine_gone(self, desk):
        desk.fake.drop_link()
        found = desk.run('get_diagnostics')
        assert found.status.state == State.DISCONNECTED


class StandIn(Platform):
    """A platform that only remembers what it was asked."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.state = ServiceState.NOT_INSTALLED
        self.installed = None

    def config_dir(self):
        return self.folder / 'config'

    def log_dir(self):
        return self.folder / 'logs'

    def install_service(self, command, folder):
        self.installed = (command, folder)
        self.state = ServiceState.RUNNING

    def start_service(self):
        self.state = ServiceState.RUNNING

    def stop_service(self):
        self.state = ServiceState.STOPPED

    def service_state(self):
        return self.state

    def keep_awake(self):
        return lambda: None

    def install_line(self, site):
        return f'install from {site}'


@pytest.fixture
def home(tmp_path):
    return StandIn(tmp_path)


class TestSetUp:

    def test_the_first_time(self, home):
        settings = service.setup(home, home.config_dir(), COMMAND, Path('/agent/current'),
                                 site='http://localhost:5001', machine_key='the-key')
        assert agent_settings.load(home.config_dir()) == settings
        assert (settings.site, settings.machine_key, settings.name) == (
            'http://localhost:5001', 'the-key', 'Shop laptop')
        assert home.installed == (COMMAND, Path('/agent/current'))

    def test_again_keeps_who_it_is_and_what_was_not_given(self, home):
        first = service.setup(home, home.config_dir(), COMMAND, Path('/agent/current'),
                              site='http://localhost:5001', machine_key='the-key',
                              name='Back bench')
        again = service.setup(home, home.config_dir(), COMMAND, Path('/agent/current'),
                              site='https://cnc.fpro.team', machine_key='')
        assert again.agent_id == first.agent_id
        assert (again.site, again.machine_key, again.name) == (
            'https://cnc.fpro.team', 'the-key', 'Back bench')


class TestStopStartStatus:

    @pytest.fixture
    def running(self, ready, home):
        """The agent answering on a port, as its settings say."""
        server = LocalApi(ready.agent, port=0).start()
        home.state = ServiceState.RUNNING
        yield ready.settings.model_copy(update={'port': server.port})
        ready.agent.hub.close()
        server.close()

    def nowhere(self):
        """Settings for a port nothing is listening on."""
        return agent_settings.new_settings(site=SITE, port=9)

    def test_status_of_an_agent_that_is_running(self, running, home):
        said = []
        assert service.status(home, running, said.append) == service.EXIT_RUNNING
        assert 'is running (kept running by this computer)' in said[0]
        assert said[1] == 'The machine is ready.'

    def test_status_says_when_a_program_is_running(self, running, home, ready):
        ready.run('machine_run_program', as_input(LONG))
        assert service.status(home, running, lambda line: None) == service.EXIT_BUSY

    def test_status_gives_the_machines_problem(self, running, home, ready):
        ready.fake.press('E-stop')
        said = []
        service.status(home, running, said.append)
        assert said[1] == f'The machine is alarm: {ready.status().problem.sentence}'

    @pytest.mark.parametrize('state, words', [
        (ServiceState.NOT_INSTALLED, 'not installed'),
        (ServiceState.STOPPED, 'is stopped'),
        (ServiceState.RUNNING, 'is not answering'),
    ])
    def test_status_when_nothing_answers(self, home, state, words):
        home.state = state
        said = []
        assert service.status(home, self.nowhere(), said.append) == service.EXIT_NOT_RUNNING
        assert words in said[0]

    def test_stop_frees_the_port_for_the_command_line(self, running, home):
        said = []
        assert service.stop(home, running, said.append) == 0
        assert home.state == ServiceState.STOPPED

    def test_stop_is_refused_while_a_program_runs(self, running, home, ready):
        ready.run('machine_run_program', as_input(LONG))
        said = []
        assert service.stop(home, running, said.append) == service.EXIT_BUSY
        assert home.state == ServiceState.RUNNING
        assert 'A program is running' in said[0]

    def test_start(self, home):
        home.state = ServiceState.STOPPED
        assert service.start(home, self.nowhere(), lambda line: None) == 0
        assert home.state == ServiceState.RUNNING
