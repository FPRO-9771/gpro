"""Turns a STEP file into a binary STL in millimeters, which is what the slicer reads.

OpenCASCADE does the work, through cascadio (slicer/requirements.txt). It runs in a program of its
own, ``python -m slicer.step in.step out.stl``: a broken file can crash it, or keep it busy for ever.
"""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

from slicer.slicing import SliceError

HERE = Path(__file__).resolve().parent
TIMEOUT = 100       # for each try
# How far a flat triangle may be from the curve, in millimeters, and how far round it may go, in
# radians. Finer than the printer can show, then as rough as can't be seen, for a large model
FINENESS = ((0.01, 0.15), (0.05, 0.4))
MOST_BYTES = 20 * 1024 * 1024       # as web/services/print_service.py


def convert(step: bytes) -> bytes:
    """
    Raises:
        SliceError: If there is no solid in it to print, or it is too detailed
    """
    with tempfile.TemporaryDirectory() as name:
        source, made = Path(name) / 'part.step', Path(name) / 'part.stl'
        source.write_bytes(step)
        for fineness in FINENESS:
            try:
                done = subprocess.run(
                    [sys.executable, '-m', 'slicer.step', str(source), str(made), *map(str, fineness)],
                    cwd=HERE.parent, timeout=TIMEOUT, capture_output=True, text=True)
            except subprocess.TimeoutExpired:
                continue
            if done.returncode:
                print(done.stdout[-2000:], done.stderr[-2000:], flush=True)     # for the service's log
                raise SliceError('That STEP file could not be read. Ask for it again, or as an STL file.')
            if made.stat().st_size <= 84:
                raise SliceError('There is nothing to print in that STEP file.')
            if made.stat().st_size <= MOST_BYTES:
                return made.read_bytes()
    raise SliceError('That STEP file is too detailed to print from. Ask for one part of it at a time.')


def stl_from_obj(obj) -> bytes:
    """An OBJ file's lines, triangles only, as a binary STL."""
    corners, triangles = [], []
    for line in obj:
        kind, *values = line.split() or ['']
        if kind == 'v':
            corners.append(struct.pack('<3f', *map(float, values[:3])))
        elif kind == 'f':
            a, b, c = (corners[int(value.split('/')[0]) - 1] for value in values)
            if a != b and b != c and a != c:
                triangles.append(b'\0' * 12 + a + b + c + b'\0\0')
    return b'\0' * 80 + struct.pack('<I', len(triangles)) + b''.join(triangles)


def main(source: str, made: str, distance: str, angle: str) -> int:
    from cascadio import step_to_obj
    obj = Path(made).with_suffix('.obj')
    failed = step_to_obj(source, str(obj), tol_linear=float(distance), tol_angular=float(angle),
                         use_colors=False)
    if failed or not obj.exists():
        return 1
    with obj.open() as lines:
        Path(made).write_bytes(stl_from_obj(lines))
    return 0


if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:]))
