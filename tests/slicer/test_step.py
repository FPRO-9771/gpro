"""STEP files into STL, with OpenCASCADE stood in for. scripts/try_slicer.py tries the real one."""
import base64
import json
import struct
import subprocess
from pathlib import Path

import pytest

from slicer import step
from slicer.server import answer_convert
from slicer.slicing import SliceError

MODEL = b'\0' * 80 + struct.pack('<I', 1) + b'\0' * 50


@pytest.fixture
def program(monkeypatch):
    """Stands in for the program that converts: leaves each of ``makes`` in turn, or raises it."""
    class Program:
        makes, code, asked = [MODEL], 0, []
    program = Program()
    program.asked = []

    def run(command, **options):
        program.asked.append(command[-2:])
        made = program.makes[len(program.asked) - 1]
        if isinstance(made, Exception):
            raise made
        Path(command[-3]).write_bytes(made)
        return subprocess.CompletedProcess(command, program.code, '', '')
    monkeypatch.setattr(step.subprocess, 'run', run)
    return program


def test_converts(program):
    assert step.convert(b'ISO-10303-21;') == MODEL and len(program.asked) == 1


def test_too_detailed_or_slow_is_tried_again_rougher(program, monkeypatch):
    monkeypatch.setattr(step, 'MOST_BYTES', len(MODEL))
    for first in (MODEL + b'\0', subprocess.TimeoutExpired('x', 1)):
        program.asked.clear()
        program.makes = [first, MODEL]
        assert step.convert(b'') == MODEL and program.asked[0] != program.asked[1]
    program.asked.clear()
    program.makes = [MODEL + b'\0'] * 2
    with pytest.raises(SliceError, match='too detailed'):
        step.convert(b'')


def test_a_broken_or_empty_file_is_refused(program):
    program.makes = [b'\0' * 84]
    with pytest.raises(SliceError, match='nothing to print'):
        step.convert(b'')
    program.asked.clear()
    program.code = -11      # it crashed
    with pytest.raises(SliceError, match='could not be read'):
        step.convert(b'')


def test_obj_to_stl():
    """Faces can name normals too, and ones with no area are left out."""
    made = step.stl_from_obj(['# x', '', 'v 0 0 0', 'v 1 0 0', 'v 0 2 0', 'vn 0 0 1',
                              'f 1//1 2//1 3//1', 'f 1 1 2'])
    assert len(made) == 84 + 50 and struct.unpack('<I', made[80:84]) == (1,)
    assert struct.unpack('<9f', made[96:132]) == (0, 0, 0, 1, 0, 0, 0, 2, 0)


def test_requests(program):
    body = json.dumps({'model': base64.b64encode(b'ISO-10303-21;').decode()}).encode()
    status, made = answer_convert(body)
    assert status == 200 and base64.b64decode(made['file']) == MODEL
    program.asked.clear()
    program.code = 1
    assert answer_convert(body)[0] == 422
    for bad in (b'', b'[]', b'{}', b'{"model": "!"}'):
        assert answer_convert(bad)[0] == 400
