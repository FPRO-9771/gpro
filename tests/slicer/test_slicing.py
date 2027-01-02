"""The slicer service, with OrcaSlicer stood in for. Its own presets are tried for real by
scripts/try_slicer.py, which needs the image."""
import base64
import json
import subprocess
import zipfile

import pytest

from slicer import slicing
from slicer.server import answer
from slicer.slicing import SliceError, slice_model

STANDARD_PLA = {'printer_model': 'Bambu Lab A1', 'nozzle_diameter': '0.4', 'filament_type': 'PLA',
                'nozzle_temperature': '220', 'wall_loops': '2', 'layer_height': '0.2',
                'enable_support': '1'}


@pytest.fixture
def orca(tmp_path, monkeypatch):
    """Stands in for OrcaSlicer: leaves files saying they were made with ``settings``."""
    for library in ('BBL.opc', 'OrcaFilamentLibrary.opc'):
        (tmp_path / library).write_bytes(b'')
    monkeypatch.setattr(slicing, 'PROFILES', tmp_path)

    class Orca:
        settings, result, code = dict(STANDARD_PLA), {'return_code': 0, 'sliced_plates': [{}]}, 0
        command, presets = None, {}
        unturned = None     # the result when it may not turn the part, if that is another
        commands = []
    orca = Orca()
    orca.commands = []

    def run(command, cwd, **options):
        orca.command = command
        orca.commands.append(command)
        orca.presets = {path.parent.name: json.loads(path.read_text())
                        for path in cwd.glob('data/user/default/*/*.json')}
        out = cwd / 'out'
        assert not list(out.iterdir())
        code, result = orca.code, orca.result
        if orca.unturned and '--allow-rotations' not in command:
            code, result = orca.unturned
        (out / 'result.json').write_text(json.dumps(result))
        (out / 'plate_1.statistics.json').write_text(
            json.dumps({'summary': {'time': 1440.4, 'weight': 6.42}}))
        with zipfile.ZipFile(out / 'part.gcode.3mf', 'w') as file:
            file.writestr(slicing.PLATE, 'G28\n' + ''.join(
                f'; {name} = {value}\n' for name, value in orca.settings.items()))
        return subprocess.CompletedProcess(command, code, '', '')
    monkeypatch.setattr(slicing.subprocess, 'run', run)
    return orca


def test_slices_with_the_presets_asked_for(orca):
    made = slice_model(b'model', 'standard', 'pla', copies=3, orient=False)
    assert (made['seconds'], made['grams']) == (1440, 6.4) and made['file'][:2] == b'PK'
    assert {kind: preset['inherits'] for kind, preset in orca.presets.items()} == {
        'machine': 'Bambu Lab A1 0.4 nozzle', 'process': '0.20mm Standard @BBL A1',
        'filament': 'Bambu PLA Basic @BBL A1'}
    # Without a version OrcaSlicer passes over a preset and uses generic settings
    assert all(preset['version'] for preset in orca.presets.values())
    assert orca.command[orca.command.index('--clone-objects') + 1] == '3'
    assert orca.command[orca.command.index('--orient') + 1] == '0'


@pytest.mark.parametrize('name, value', [
    ('printer_model', ''), ('nozzle_temperature', '200'), ('wall_loops', None)])
def test_a_file_made_with_other_settings_is_refused(orca, name, value):
    """OrcaSlicer reports success when it has fallen back to generic settings."""
    orca.settings = {**STANDARD_PLA, name: value}
    with pytest.raises(SliceError, match='Do not print this'):
        slice_model(b'model', 'standard', 'pla')


def test_what_does_not_fit_is_refused(orca):
    orca.result = {'return_code': 0, 'sliced_plates': [{}, {}]}
    with pytest.raises(SliceError, match='does not fit'):
        slice_model(b'model', 'standard', 'pla')
    orca.code, orca.result = 206, {
        'return_code': -50, 'error_string': 'No object is fully inside the print volume.'}
    with pytest.raises(SliceError, match='does not fit'):
        slice_model(b'model', 'standard', 'pla')
    orca.result = {'return_code': -6, 'error_string': 'The input model file can not be parsed.'}
    with pytest.raises(SliceError, match='can not be parsed'):
        slice_model(b'model', 'standard', 'pla')


@pytest.mark.parametrize('code, result', [
    (206, {'return_code': -50, 'error_string': 'No object is fully inside the print volume.'}),
    (0, {'return_code': 0, 'sliced_plates': [{}, {}]})])
def test_what_only_fits_unturned_is_tried_that_way(orca, code, result):
    """OrcaSlicer can turn a part that fits as drawn until it is longer than the bed."""
    orca.code, orca.result = code, result
    orca.unturned = 0, {'return_code': 0, 'sliced_plates': [{}]}
    assert slice_model(b'model', 'standard', 'pla')['seconds'] == 1440
    turned, unturned = orca.commands
    assert unturned == [{'--allow-rotations': '--align-to-y-axis=0'}.get(word, word) for word in turned]
    assert turned[-1] == unturned[-1] and turned[-1].endswith('part.stl')


def test_only_what_does_not_fit_is_tried_again(orca):
    slice_model(b'model', 'standard', 'pla')
    assert len(orca.commands) == 1
    orca.code, orca.result = 1, {'return_code': -6, 'error_string': 'The input model file can not be parsed.'}
    with pytest.raises(SliceError):
        slice_model(b'model', 'standard', 'pla')
    assert len(orca.commands) == 2


def test_every_preset_says_what_to_check():
    presets = slicing.presets()
    for choice in (presets['printer'], *presets['filaments'].values(), *presets['strengths'].values()):
        assert choice['parent'] and choice['expect']


def test_requests(orca):
    body = {'model': base64.b64encode(b'model').decode(), 'strength': 'standard', 'filament': 'pla'}
    status, made = answer(json.dumps(body).encode())
    assert status == 200 and base64.b64decode(made['file'])[:2] == b'PK'
    assert answer(json.dumps({**body, 'filament': 'wood'}).encode())[0] == 422
    assert answer(json.dumps({**body, 'copies': 99}).encode())[0] == 422
    for bad in (b'', b'[]', b'{}', json.dumps({**body, 'model': '!'}).encode()):
        assert answer(bad)[0] == 400
