"""The agent package: what the site publishes and the shop laptop installs."""
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest

from machine import package
from machine.package import (
    ARCHIVE_NAME, REQUIREMENTS_FILE, ROOT, SCRIPTS, VERSION_FILE, build, script,
)
from machine.server import service
from machine.server.platform import macos
from machine.server.settings import DEFAULT_PORT, FILE_NAME


@pytest.fixture(scope='module')
def built():
    return build()


@pytest.fixture
def copy(tmp_path):
    """A copy of the repository's code, to change."""
    for folder in ('machine', 'opcore', 'src'):
        shutil.copytree(ROOT / folder, tmp_path / folder,
                        ignore=shutil.ignore_patterns('__pycache__'))
    return tmp_path


class TestWhatIsInIt:

    def test_all_of_the_agent_and_the_op_core(self, built):
        for path in list((ROOT / 'machine').rglob('*.py')) + list((ROOT / 'opcore').rglob('*.py')):
            if '__pycache__' not in path.parts:
                assert path.relative_to(ROOT).as_posix() in built.files
        assert REQUIREMENTS_FILE in built.files

    def test_from_the_engine_only_what_the_agent_imports(self, built):
        borrowed = {name for name in built.files if not name.startswith(('machine/', 'opcore/'))}
        assert {'src/utils/units.py', 'src/utils/gcode_reader.py',
                'src/utils/program_checks.py'} <= borrowed
        assert 'src/gcode_generator.py' not in borrowed
        assert all(name.startswith('src/') for name in borrowed)
        # GPRO's own load the whole engine
        assert built.files['src/__init__.py'] == b'' == built.files['src/utils/__init__.py']

    def test_never_the_settings_file_or_anything_but_code(self, built):
        assert not [name for name in built.files if name.endswith(FILE_NAME)]
        assert not [name for name in built.files
                    if not name.endswith(('.py', '.json', '.txt', 'VERSION'))]
        assert not [name for name in built.files if name.startswith(('web/', 'tests/'))]

    def test_the_archive_holds_those_files(self, built):
        with tarfile.open(fileobj=io.BytesIO(built.archive)) as tar:
            assert sorted(tar.getnames()) == sorted(built.files)
            assert tar.extractfile('machine/contract.py').read() == built.files['machine/contract.py']

    def test_it_imports_on_its_own(self, built, tmp_path):
        """Unpacked somewhere with nothing else of the repository in reach, every
        module of the agent imports. What is missing from the package fails here."""
        with tarfile.open(fileobj=io.BytesIO(built.archive)) as tar:
            tar.extractall(tmp_path)
        modules = sorted(
            name[:-len('.py')].replace('/', '.').removesuffix('.__init__')
            for name in built.files
            if name.endswith('.py') and name.split('/')[-1] != '__main__.py')
        check = tmp_path / 'check_imports.py'
        check.write_text(
            'import importlib, sys\n'
            f'assert {str(ROOT)!r} not in sys.path, sys.path\n'
            f'for name in {modules!r}:\n    importlib.import_module(name)\n'
            'import machine.server\n'
            'print(machine.server.AGENT_VERSION)\n')
        # The script's own folder, the package, is where it looks first
        result = subprocess.run([sys.executable, str(check)], cwd=tmp_path,
                                capture_output=True, text=True, env={'PATH': '/usr/bin:/bin'})
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == built.version


class TestTheVersion:

    def test_the_same_files_give_the_same_package(self, built):
        again = build()
        assert (again.version, again.archive) == (built.version, built.archive)
        assert built.files[VERSION_FILE].decode().strip() == built.version
        assert len(built.version) == package.VERSION_LENGTH

    def test_a_checkout_has_no_version(self):
        from machine.server import AGENT_VERSION, DEV_VERSION
        assert AGENT_VERSION == DEV_VERSION
        assert not (ROOT / VERSION_FILE).exists()

    def test_a_change_to_the_agent_is_a_new_version(self, built, copy):
        assert build(copy).version == built.version
        with open(copy / 'machine' / 'contract.py', 'a') as file:
            file.write('\n# changed\n')
        assert build(copy).version != built.version

    def test_a_change_to_the_reader_is_a_new_version(self, built, copy):
        with open(copy / 'src' / 'utils' / 'gcode_reader.py', 'a') as file:
            file.write('\n# changed\n')
        assert build(copy).version != built.version

    def test_a_change_to_the_rest_of_gpro_is_not(self, built, copy):
        with open(copy / 'src' / 'gcode_generator.py', 'a') as file:
            file.write('\n# changed\n')
        (copy / 'web').mkdir()
        (copy / 'web' / 'page.py').write_text('x = 1\n')
        assert build(copy).version == built.version

    def test_a_fix_to_an_install_script_is_not(self, built, copy):
        with open(copy / package.SCRIPT_FOLDER / 'install.sh', 'a') as file:
            file.write('\n# changed\n')
        assert build(copy).version == built.version


class TestTheScripts:

    def test_the_site_is_filled_in(self):
        text = script('install.sh', 'http://localhost:5001/')
        assert 'SITE="${GPRO_SITE:-http://localhost:5001}"' in text

    def test_only_the_scripts(self):
        with pytest.raises(KeyError):
            script('macos.py', 'https://cnc.fpro.team')

    @pytest.mark.parametrize('name', SCRIPTS)
    def test_the_shell_can_read_it(self, name):
        result = subprocess.run(['sh', '-n', str(ROOT / package.SCRIPT_FOLDER / name)],
                                capture_output=True, text=True)
        assert result.returncode == 0, result.stderr

    @pytest.mark.parametrize('name', SCRIPTS)
    def test_it_runs_only_once_it_has_all_arrived(self, name):
        """Under ``curl | sh`` a download cut short must not run half a script:
        everything is in ``main``, called on the last line."""
        lines = (ROOT / package.SCRIPT_FOLDER / name).read_text().rstrip().splitlines()
        assert lines[-1] == 'main "$@"'

    def test_questions_are_asked_of_the_terminal(self):
        """Standard input is the script itself."""
        text = (ROOT / package.SCRIPT_FOLDER / 'install.sh').read_text()
        reads = [line for line in text.splitlines() if 'read ' in line and not
                 line.lstrip().startswith('#')]
        assert reads and all('< /dev/tty' in line for line in reads)

    def test_the_scripts_and_the_code_use_the_same_names(self):
        install = (ROOT / package.SCRIPT_FOLDER / 'install.sh').read_text()
        uninstall = (ROOT / package.SCRIPT_FOLDER / 'uninstall.sh').read_text()
        for text in (install, uninstall):
            assert f'Application Support/{macos.FOLDER}"' in text
            assert f'EXIT_BUSY={service.EXIT_BUSY}' in text
        assert f'ARCHIVE="{ARCHIVE_NAME}"' in install
        assert f'GPRO_AGENT_PORT:-{DEFAULT_PORT}' in install
        assert 'machine/server/VERSION' in install and VERSION_FILE == 'machine/server/VERSION'
        assert f'-r "$target/{REQUIREMENTS_FILE}"' in install
        assert f'LABEL="{macos.LABEL}"' in uninstall
        assert f'Logs/{macos.FOLDER}"' in uninstall

    def test_the_install_check_says_which_site_it_is(self):
        """The agent answers no request without the site's Origin."""
        install = (ROOT / package.SCRIPT_FOLDER / 'install.sh').read_text()
        assert '-H "Origin: $SITE"' in install


class TestTheDeploy:

    def test_the_upload_keeps_what_the_package_is_built_from(self):
        ignored = [line.strip().rstrip('/') for line in (ROOT / '.gcloudignore').read_text().splitlines()]
        for name in ('machine', 'opcore', 'src', '*.sh', '*.txt', '*.py'):
            assert name not in ignored
