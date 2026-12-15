"""What an install remembers, and where the platform keeps it."""
import ast
from pathlib import Path
import re
import stat

from machine.server import platform, settings as agent_settings
from machine.server.settings import DEFAULT_PORT, DEFAULT_SITE, FILE_NAME

ROOT = Path(__file__).resolve().parents[3]
PLATFORM_FOLDER = ROOT / 'machine' / 'server' / 'platform'


class TestSettings:

    def test_the_first_time_an_id_is_made_and_kept(self, tmp_path):
        first = agent_settings.load_or_create(tmp_path / 'agent')
        again = agent_settings.load_or_create(tmp_path / 'agent')
        assert first == again
        assert len(first.agent_id) == 32
        assert (first.name, first.site, first.port) == ('Shop laptop', DEFAULT_SITE, DEFAULT_PORT)
        assert first.machine_key is None

    def test_two_installs_are_two_agents(self, tmp_path):
        one = agent_settings.load_or_create(tmp_path / 'one')
        two = agent_settings.load_or_create(tmp_path / 'two')
        assert one.agent_id != two.agent_id

    def test_nothing_saved_yet(self, tmp_path):
        assert agent_settings.load(tmp_path) is None

    def test_the_file_holds_the_key_so_only_its_owner_reads_it(self, tmp_path):
        agent_settings.save(tmp_path, agent_settings.new_settings(machine_key='secret'))
        mode = stat.S_IMODE((tmp_path / FILE_NAME).stat().st_mode)
        assert mode == 0o600
        assert agent_settings.load(tmp_path).machine_key == 'secret'


class TestThePlatform:

    def test_this_system_has_its_folders(self):
        here = platform.current()
        assert here.config_dir().is_absolute() and here.log_dir().is_absolute()
        assert here.config_dir() != here.log_dir()

    def test_nothing_outside_the_platform_folder_knows_which_system_it_is_on(self):
        """So that Windows or Linux later is one new file, not a search through
        the code."""
        words = re.compile(
            r'~/Library|Library/|launchctl|LaunchAgent|caffeinate|APPDATA|systemd|'
            r'sys\.platform|platform\.system|os\.name|darwin|win32|\.plist', re.IGNORECASE)
        found = []
        for folder in ('machine', 'opcore'):
            for path in sorted((ROOT / folder).rglob('*.py')):
                if PLATFORM_FOLDER in path.parents:
                    continue
                for number, line in enumerate(path.read_text().splitlines(), 1):
                    if words.search(line):
                        found.append(f'{path.relative_to(ROOT)}:{number}: {line.strip()}')
        assert found == []

    def test_only_the_platform_folder_imports_the_modules_that_ask(self):
        for path in sorted((ROOT / 'machine' / 'server').rglob('*.py')):
            if PLATFORM_FOLDER in path.parents:
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Import):
                    assert 'platform' not in [alias.name for alias in node.names], path
