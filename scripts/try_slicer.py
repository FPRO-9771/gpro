#!/usr/bin/env python3
"""
Slice a 1 inch cube with every preset, and read a STEP file, on a real slicer.

Run it after changing slicer/ or its version of OrcaSlicer. The slicer refuses a file whose
settings aren't what presets.json expects, so this passing means they were used.

    docker build -t gpro-slicer -f slicer/Dockerfile .
    docker run --rm -p 8099:8080 gpro-slicer
    SLICER_URL=http://127.0.0.1:8099 python scripts/try_slicer.py [some.stl or some.step]
"""
import struct
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from slicer.slicing import presets  # noqa: E402
from web.services.errors import ServiceError  # noqa: E402
from web.services.model_file import read_model  # noqa: E402
from web.services.print_service import model_size  # noqa: E402
from web.services.slicer_client import SlicerClient  # noqa: E402

# A block 10 x 20 x 30 mm
STEP = Path(__file__).resolve().parent.parent / 'tests' / 'slicer' / 'block.step'
STEP_SIZE = [10, 20, 30]


def cube(side=25.4):
    """A cube as a binary STL."""
    triangles = []
    for axis, end in product(range(3), (0, 1)):
        corners = []
        for u, v in ((0, 0), (1, 0), (1, 1), (0, 1)):
            corner = [0, 0, 0]
            corner[axis], corner[(axis + 1) % 3], corner[(axis + 2) % 3] = end * side, u * side, v * side
            corners.append(corner)
        a, b, c, d = corners if end else corners[::-1]
        triangles += [(a, b, c), (a, c, d)]
    return b'\0' * 80 + struct.pack('<I', len(triangles)) + b''.join(
        struct.pack('<12fH', 0, 0, 0, *a, *b, *c, 0) for a, b, c in triangles)


def main():
    failed = False
    try:
        made = read_model(STEP.read_bytes())
        print(f'STEP file  {model_size(made)} mm, and it should be {STEP_SIZE}')
        failed = model_size(made) != STEP_SIZE
    except ServiceError as error:
        failed = True
        print(f'STEP file  FAILED: {error.message}')
    model = read_model(Path(sys.argv[1]).read_bytes()) if len(sys.argv) > 1 else cube()
    for strength, filament in product(presets()['strengths'], presets()['filaments']):
        try:
            made = SlicerClient.slice(model, strength, filament, 1, True)
            print(f'{strength:10}{filament:6}{made["seconds"] / 60:6.0f} min {made["grams"]:6.1f} g')
        except ServiceError as error:
            failed = True
            print(f'{strength:10}{filament:6} FAILED: {error.message}')
    sys.exit(failed)


if __name__ == '__main__':
    main()
