"""The layers of the agent, kept apart by reading every file's imports.

See ``plans/machine-control/contract.md``, "The rules", and the "May import" row
at the top of each unit's plan.
"""
import ast
from pathlib import Path
from typing import Iterable, List, Set

ROOT = Path(__file__).resolve().parents[2]

BELOW = ('machine.mapper', 'machine.grbl')
# Built against the contract alone: none of it may know what is below the line.
ABOVE = ['machine/contract.py', 'machine/rules.py', 'machine/rig.py', 'machine/fake.py',
         'machine/cli.py', 'machine/report.py', 'machine/compare.py', 'machine/precut.py',
         'machine/server']
# All that the site may import from the agent: the contract, the report, and the
# builder of the package it publishes.
SITE_MAY_IMPORT = ('machine.contract', 'machine.report', 'machine.package')


def files(*paths: str) -> List[Path]:
    found = []
    for path in paths:
        target = ROOT / path
        found += sorted(target.rglob('*.py')) if target.is_dir() else [target] * target.exists()
    return found


def imports(path: Path) -> Set[str]:
    """Every module a file imports, by its full name."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            names.add(node.module)
            # "from machine import rules" imports machine.rules
            names.update(f'{node.module}.{alias.name}' for alias in node.names)
    return names


def within(name: str, packages: Iterable[str]) -> bool:
    return any(name == package or name.startswith(package + '.') for package in packages)


def offenders(paths: List[Path], forbidden) -> List[str]:
    return [f'{path.relative_to(ROOT)} imports {name}'
            for path in paths for name in sorted(imports(path)) if forbidden(name)]


def test_nothing_above_the_line_imports_anything_below_it():
    assert offenders(files(*ABOVE), lambda name: within(name, BELOW)) == []


def test_the_site_imports_only_the_contract_the_report_and_the_package_builder():
    assert offenders(
        files('web', 'app.py'),
        lambda name: within(name, ['machine']) and name != 'machine'
        and not within(name, SITE_MAY_IMPORT)) == []
    assert offenders(files('web', 'app.py'), lambda name: name == 'machine') == []


def test_the_agent_imports_nothing_from_the_site():
    assert offenders(files('machine'), lambda name: within(name, ['web', 'flask', 'app'])) == []


def test_the_contract_imports_only_pydantic_and_the_standard_library():
    assert offenders(files('machine/contract.py'),
                     lambda name: within(name, ['machine', 'src', 'web'])) == []


def test_the_rig_imports_only_the_standard_library():
    assert offenders(files('machine/rig.py'),
                     lambda name: within(name, ['machine', 'src', 'web', 'pydantic'])) == []


def test_the_cnc_half_does_not_know_the_contract_exists():
    allowed = ('machine.grbl', 'machine.rig')
    assert offenders(
        files('machine/grbl'),
        lambda name: within(name, ['machine']) and name != 'machine'
        and not within(name, allowed)) == []


def test_the_mapper_knows_the_contract_and_the_cnc_half_and_nothing_else_of_the_agent():
    # machine.precut: the checks before a cut, made by every machine
    allowed = ('machine.contract', 'machine.rules', 'machine.rig', 'machine.precut',
               'machine.grbl', 'machine.mapper')
    assert offenders(
        files('machine/mapper'),
        lambda name: within(name, ['machine']) and name != 'machine'
        and not within(name, allowed)) == []


def test_the_gpro_half_knows_the_contract_the_report_and_the_op_core():
    allowed = ('machine.contract', 'machine.report', 'machine.server')
    start_up = ROOT / 'machine/server/__main__.py'   # also takes the machine it is given
    assert offenders(
        [path for path in files('machine/server') if path != start_up],
        lambda name: within(name, ['machine', 'src']) and name != 'machine'
        and not within(name, allowed)) == []
    assert offenders([start_up], lambda name: within(name, ['machine']) and name != 'machine'
                     and not within(name, allowed + ('machine.choose',))) == []


def test_one_file_chooses_the_machine_and_only_start_up_files_use_it():
    both_sides = [path for path in files('machine')
                  if any(within(name, BELOW) for name in imports(path))
                  and not within('machine.' + '.'.join(path.relative_to(ROOT / 'machine').parts),
                                 BELOW)]
    assert both_sides == [ROOT / 'machine/choose.py']
    users = [path.relative_to(ROOT).as_posix() for path in files('machine')
             if 'machine.choose' in imports(path)]
    assert users == ['machine/__main__.py', 'machine/server/__main__.py']


def test_the_op_core_imports_only_pydantic_and_the_standard_library():
    assert offenders(files('opcore'),
                     lambda name: within(name, ['machine', 'src', 'web', 'flask', 'app'])) == []


def test_the_report_imports_only_the_contract():
    assert offenders(files('machine/report.py'),
                     lambda name: within(name, ['machine', 'src', 'web', 'opcore'])
                     and name != 'machine' and not within(name, ['machine.contract'])) == []


def test_the_package_builder_imports_only_the_standard_library():
    assert offenders(files('machine/package.py'),
                     lambda name: within(name, ['machine', 'src', 'web', 'opcore', 'pydantic'])) == []


def test_these_tests_can_see_the_files():
    assert files('opcore') and files('machine/server') and files('machine/choose.py')
    assert files('machine/contract.py') and files('machine/grbl') and files('web')
    assert files('machine/mapper')
    assert 'machine.contract' in imports(ROOT / 'machine/rules.py')
