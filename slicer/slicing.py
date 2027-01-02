"""Turns a 3D model into a print file, by running OrcaSlicer with no screen.

OrcaSlicer can finish without a complaint having ignored the presets, and leave a file with
generic settings that must not be printed. So what it wrote is read back, and refused unless
it is what presets.json expects.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORCA = os.environ.get('ORCA', '/opt/orcaslicer/AppRun')
PROFILES = Path(os.environ.get('ORCA_PROFILES', '/opt/orcaslicer/resources/profiles'))
# A user preset is only read if it says which version made it
PRESET_VERSION = '2.5.0.0'
TIMEOUT = 240
MOST_COPIES = 20
TOO_BIG = 'That does not fit on the printer. Print fewer at a time, or a smaller part.'
PLATE = 'Metadata/plate_1.gcode'


class SliceError(Exception):
    """Why a model can't be printed, in words for the person who asked."""


class TooBig(SliceError):
    """It doesn't fit, at least not the way it was laid on the bed."""

    def __init__(self):
        super().__init__(TOO_BIG)


def presets():
    return json.loads((HERE / 'presets.json').read_text())


def _write_preset(folder: Path, kind: str, name: str, choice: dict) -> Path:
    path = folder / 'user' / 'default' / kind / f'{name}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    ids = {'machine': {'printer_settings_id': name}, 'process': {'print_settings_id': name},
           'filament': {'filament_settings_id': [name]}}[kind]
    path.write_text(json.dumps({
        'type': kind, 'from': 'User', 'name': name, 'inherits': choice['parent'],
        'version': PRESET_VERSION, **ids, **choice.get('settings', {})}))
    return path


def settings_in(gcode: str) -> dict:
    """The settings a G-code file says it was made with."""
    return dict(re.findall(r'^; (\w+) = (.*)$', gcode, re.MULTILINE))


def check(gcode: str, *choices: dict) -> None:
    """Refuse G-code that wasn't made with the presets that were asked for."""
    found = settings_in(gcode)
    for choice in choices:
        for name, wanted in choice['expect'].items():
            if found.get(name) != wanted:
                raise SliceError(
                    f'The slicer did not use the right settings ({name} is '
                    f'{found.get(name) or "missing"}, not {wanted}). Do not print this. Tell a mentor.')


def slice_model(model: bytes, strength: str, filament: str, copies: int = 1,
                orient: bool = True) -> dict:
    """
    Slice an STL in millimeters.

    Args:
        orient: Let the slicer choose which way up, or leave the model as it was drawn

    Returns:
        The print file ('file', a .gcode.3mf), 'seconds' and 'grams'
    """
    every = presets()
    try:
        process, material = every['strengths'][strength], every['filaments'][filament]
    except KeyError as error:
        raise SliceError(f'There is no preset called {error}.')
    if not 1 <= copies <= MOST_COPIES:
        raise SliceError(f'Print between 1 and {MOST_COPIES} at a time.')

    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        data, out = folder / 'data', folder / 'out'
        (data / 'system').mkdir(parents=True)
        for library in ('BBL.opc', 'OrcaFilamentLibrary.opc'):
            shutil.copy(PROFILES / library, data / 'system')
        machine_file = _write_preset(data, 'machine', 'GPRO printer', every['printer'])
        process_file = _write_preset(data, 'process', f'GPRO {process["label"]}', process)
        filament_file = _write_preset(data, 'filament', f'GPRO {material["label"]}', material)
        (folder / 'part.stl').write_bytes(model)

        until = time.monotonic() + TIMEOUT      # for both tries: whoever asked only waits so long

        def run(turn: bool) -> dict:
            shutil.rmtree(out, ignore_errors=True)      # nothing left from the try before
            out.mkdir()
            command = [ORCA, '--datadir', str(data), '--debug', '1',
                       '--load-settings', f'{machine_file};{process_file}',
                       '--load-filaments', str(filament_file),
                       '--curr-bed-type', every['printer']['bed'],
                       '--ensure-on-bed', '--orient', '1' if orient else '0',
                       '--arrange', '1', '--allow-rotations' if turn else '--align-to-y-axis=0',
                       *(['--clone-objects', str(copies)] if copies > 1 else []),
                       '--slice', '0', '--export-statistics', '--outputdir', str(out),
                       '--export-3mf', 'part.gcode.3mf', str(folder / 'part.stl')]
            try:
                done = subprocess.run(command, cwd=folder,
                                      timeout=max(1, until - time.monotonic()),
                                      capture_output=True, text=True,
                                      env={**os.environ, 'HOME': name, 'XDG_RUNTIME_DIR': name})
            except subprocess.TimeoutExpired:
                raise SliceError('This part took too long to slice.')
            return _result(out, done, every['printer'], process, material)

        try:
            return run(turn=True)
        except TooBig:
            # OrcaSlicer turns a part so its long side runs along Y, as the A1's bed moves that way,
            # and again for the smallest rectangle around it. Either can make one that fits as it was
            # drawn longer than the bed. Leaving out --allow-rotations stops only the second.
            return run(turn=False)


def _result(out: Path, done, *choices: dict) -> dict:
    result = out / 'result.json'
    said = json.loads(result.read_text()) if result.exists() else {}
    if done.returncode or said.get('return_code'):
        print(done.stdout[-2000:], done.stderr[-2000:], flush=True)     # for the service's log
        why = said.get('error_string') or 'it stopped without saying why.'
        if 'inside the print volume' in why:
            raise TooBig()
        raise SliceError(f'The slicer could not do this part: {why}')
    if len(said.get('sliced_plates', [])) != 1:
        raise TooBig()
    file = out / 'part.gcode.3mf'
    with zipfile.ZipFile(file) as inside:
        if PLATE not in inside.namelist():
            raise SliceError('The slicer made no print file.')
        check(inside.read(PLATE).decode(errors='replace'), *choices)
    summary = json.loads((out / 'plate_1.statistics.json').read_text())['summary']
    return {'file': file.read_bytes(), 'seconds': round(summary['time']),
            'grams': round(summary['weight'], 1)}
