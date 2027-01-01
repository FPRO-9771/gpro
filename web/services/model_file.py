"""Reading a 3D model someone sent as a file: STL or STEP in, a binary STL in millimeters out.

What a file is goes by what is in it, not by its name.
"""
import re
import struct

import numpy as np

from web.services.errors import InvalidError
from web.services.slicer_client import SlicerClient

MOST_FILE_BYTES = 20 * 1024 * 1024      # Cloud Run takes no more than 32 MiB, and the slicer gets it as text
MM = {'mm': 1, 'in': 25.4}
_TRIANGLE = np.dtype([('v', '<f4', (4, 3)), ('_', '<u2')])
_VERTEX = re.compile(rb'vertex\s+(\S+)\s+(\S+)\s+(\S+)')


def read_model(content: bytes, units: str = 'mm') -> bytes:
    """
    A model's file as a binary STL in millimeters.

    Args:
        units: What an STL is in, 'mm' or 'in', as it doesn't say. A STEP file says

    Raises:
        InvalidError: If it isn't an STL or STEP file with something in it
        ConflictError: If it is a STEP file, and the slicer, which reads those, can't be reached
    """
    if len(content) > MOST_FILE_BYTES:
        raise InvalidError(f'That file is too big. The most is {MOST_FILE_BYTES // 1024 ** 2} MB.')
    if b'ISO-10303-21' in content[:1000]:
        return SlicerClient.convert(content)
    triangles = _binary(content)
    if triangles is None:
        triangles = _text(content)
    if triangles is None:
        raise InvalidError("GPRO can't read that file. Ask for it as a STEP or STL file.")
    triangles['v'][:, 1:] *= MM[units]
    return b'\0' * 80 + struct.pack('<I', len(triangles)) + triangles.tobytes()


def _binary(content: bytes):
    """The triangles of a binary STL, or None if it isn't one. Some of those begin with "solid"
    too, as text ones do, so it goes by the length."""
    count = struct.unpack('<I', content[80:84])[0] if len(content) >= 84 else 0
    if not count or len(content) != 84 + 50 * count:
        return None
    return np.frombuffer(content, offset=84, dtype=_TRIANGLE).copy()


def _text(content: bytes):
    """The triangles of a text STL, or None if it isn't one."""
    if not content.lstrip()[:5].lower() == b'solid':
        return None
    try:
        corners = np.array(_VERTEX.findall(content), dtype='S32').astype('<f4')
    except ValueError:
        return None
    if not len(corners) or len(corners) % 3:
        return None
    triangles = np.zeros(len(corners) // 3, dtype=_TRIANGLE)
    triangles['v'][:, 1:] = corners.reshape(-1, 3, 3)
    return triangles
