"""The wall round onshape_export: GPRO never depends on it, and it can't change a part."""
import ast
import copy
from pathlib import Path

from tests.onshape_export.parts import cuts, export, outline, part, SHEET, TOOLS

from onshape_export import export_part

ROOT = Path(__file__).resolve().parents[2]


def _imports(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (name.name for name in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
            yield from (f'{node.module}.{name.name}' for name in node.names)


def test_gpro_does_not_import_the_exporter():
    files = [ROOT / 'app.py', ROOT / 'config.py', *(ROOT / 'src').rglob('*.py'), *(ROOT / 'web').rglob('*.py')]
    assert len(files) > 50
    offenders = [str(path.relative_to(ROOT)) for path in files
                 if any(name.split('.')[0] == 'onshape_export' for name in _imports(path))]
    assert offenders == []


def test_the_exporter_does_not_use_the_database():
    for path in (ROOT / 'onshape_export').rglob('*.py'):
        for name in _imports(path):
            assert not name.startswith(('web.models', 'web.extensions', 'flask', 'sqlalchemy')), path.name


def test_only_the_sender_talks_to_onshape():
    users = {path.name for path in (ROOT / 'onshape_export').rglob('*.py')
             if any(name.split('.')[0] in ('requests', 'urllib', 'http') for name in _imports(path))}
    assert users == {'sender.py'}


def test_the_part_is_left_as_it_was():
    data = part(cuts(outline(radius=0.5)))
    before = copy.deepcopy(data)
    assert export_part(data, SHEET, TOOLS).features
    assert data == before
