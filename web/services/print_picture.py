"""The picture of a print: what the printer's screen and GPRO show while it prints.

OrcaSlicer draws no pictures without a screen, so this draws one from the models in the
finished print file, the way up and as many as will be printed.
"""
import io
import re
import threading
import zipfile
from typing import Dict, List, Tuple

import numpy as np
from PIL import Image

SIZE = 512              # As Bambu Studio makes them: one big, one small
SMALL = 128
VERSION = 1             # Raise it when the picture changes, so print files are made afresh
_DRAWN = 1024           # Drawn bigger, then shrunk, so edges are smooth
_AT_ONCE = 200_000      # Pixels worked on together, to keep memory small
MOST_TRIANGLES = 200_000    # On the whole plate. More has no picture: GPRO's memory is small
_COLOR = np.array([242, 117, 78], dtype=np.float32)
_one_at_a_time = threading.Lock()
_MODEL = '3D/3dmodel.model'
_THUMBNAILS = (
    ('plate_1.png', 'http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail'),
    ('plate_1.png', 'http://schemas.bambulab.com/package/2021/cover-thumbnail-middle'),
    ('plate_1_small.png', 'http://schemas.bambulab.com/package/2021/cover-thumbnail-small'),
)


def add_picture(print_file: bytes) -> Tuple[bytes, bytes]:
    """
    Put a picture of the print in its print file.

    Returns:
        The print file with the picture in it, and the picture, a PNG

    Raises:
        ValueError: If there is no model in the file to draw
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(print_file))
        with _one_at_a_time:
            picture = draw(_triangles(archive))
        relationships = archive.read('_rels/.rels').decode()
        settings = archive.read('Metadata/model_settings.config').decode()
    except (zipfile.BadZipFile, KeyError, IndexError) as error:
        raise ValueError(f'This print file has no model to draw: {error}') from error

    links = ''.join(f' <Relationship Target="/Metadata/{name}" Id="gpro-{number}" Type="{kind}"/>\n'
                    for number, (name, kind) in enumerate(_THUMBNAILS))
    changed = {
        '_rels/.rels': relationships.replace('</Relationships>', f'{links}</Relationships>'),
        'Metadata/model_settings.config': settings.replace(
            '    <model_instance>',
            '    <metadata key="thumbnail_file" value="Metadata/plate_1.png"/>\n    <model_instance>', 1),
        'Metadata/plate_1.png': _png(picture, SIZE),
        'Metadata/plate_1_small.png': _png(picture, SMALL),
    }
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as made:
        for item in archive.infolist():
            if item.filename not in changed:
                made.writestr(item, archive.read(item), zipfile.ZIP_DEFLATED)
        for name, content in changed.items():
            made.writestr(name, content)
    return out.getvalue(), changed['Metadata/plate_1.png']


def _png(picture: Image.Image, size: int) -> bytes:
    out = io.BytesIO()
    picture.resize((size, size), Image.Resampling.LANCZOS).save(out, 'PNG')
    return out.getvalue()


# --- The models in a print file ---

def _attributes(tag: str) -> Dict[str, str]:
    return dict(re.findall(r'([\w:]+)="([^"]*)"', tag))


def _moved(triangles: np.ndarray, tag: Dict[str, str]) -> np.ndarray:
    """Triangles where a 3MF transform puts them: 3 rows that turn, and one that moves."""
    if 'transform' not in tag:
        return triangles
    matrix = np.array(tag['transform'].split(), dtype=np.float32).reshape(4, 3)
    return triangles @ matrix[:3] + matrix[3]


def _triangles(archive: zipfile.ZipFile) -> np.ndarray:
    """Every triangle on the plate: (count, 3 corners, xyz) in millimeters."""
    files: Dict[str, Dict[str, str]] = {}

    def objects(file: str) -> Dict[str, str]:
        if file not in files:
            files[file] = dict(re.findall(r'<object\b[^>]*?\bid="(\d+)"[^>]*>(.*?)</object>',
                                          archive.read(file).decode(), re.DOTALL))
        return files[file]

    def shape(file: str, id: str) -> np.ndarray:
        content = objects(file)[id]
        corners = np.array(re.findall(r'<vertex x="([^"]+)" y="([^"]+)" z="([^"]+)"', content),
                           dtype=np.float32)
        found: List[np.ndarray] = []
        if len(corners):
            found.append(corners[np.array(re.findall(
                r'<triangle v1="(\d+)" v2="(\d+)" v3="(\d+)"', content), dtype=np.int64)])
        for tag in map(_attributes, re.findall(r'<component\b[^>]*>', content)):
            inside = tag.get('p:path', f'/{file}').lstrip('/')
            found.append(_moved(shape(inside, tag['objectid']), tag))
        return np.concatenate(found) if found else np.empty((0, 3, 3), dtype=np.float32)

    def count(file: str, id: str) -> int:
        content = objects(file)[id]
        return content.count('<triangle ') + sum(
            count(tag.get('p:path', f'/{file}').lstrip('/'), tag['objectid'])
            for tag in map(_attributes, re.findall(r'<component\b[^>]*>', content)))

    items = list(map(_attributes, re.findall(r'<item\b[^>]*>', archive.read(_MODEL).decode())))
    if sum(count(_MODEL, tag['objectid']) for tag in items) > MOST_TRIANGLES:
        raise ValueError('It is too detailed to draw')
    every = [_moved(shape(_MODEL, tag['objectid']), tag) for tag in items]
    if not sum(map(len, every)):
        raise ValueError('There is nothing on the plate')
    return np.concatenate(every)


# --- Drawing ---

def draw(triangles: np.ndarray) -> Image.Image:
    """Draw triangles from the front, right and above, on a clear background."""
    sides = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    length = np.linalg.norm(sides, axis=1)
    triangles, sides = triangles[length > 0], sides[length > 0] / length[length > 0, None]

    toward = np.array([.45, -.7, .62]) / np.linalg.norm([.45, -.7, .62])    # the eye
    right = np.cross([0, 0, 1], toward)
    right /= np.linalg.norm(right)
    up = np.cross(toward, right)
    facing = sides @ toward > 0
    triangles, sides = triangles[facing], sides[facing]
    if not len(triangles):
        raise ValueError('There is nothing to draw')

    # Each face is one shade, lit from above and a little from the right
    light = np.array([.35, -.35, .87])
    shade = (.35 + .65 * np.clip(sides @ light, 0, 1))[:, None]
    colors = np.clip(_COLOR * shade, 0, 255).astype(np.uint8)

    flat = np.stack([triangles @ right, -(triangles @ up)], axis=-1)
    depth = triangles @ toward
    low, high = flat.min(axis=(0, 1)), flat.max(axis=(0, 1))
    scale = _DRAWN * .9 / max(high - low)
    flat = (flat - (low + high) / 2) * scale + _DRAWN / 2

    nearest = np.full(_DRAWN * _DRAWN, -np.inf, dtype=np.float32)
    owner = np.full(_DRAWN * _DRAWN, -1, dtype=np.int64)
    first = np.clip(np.floor(flat.min(axis=1)), 0, _DRAWN - 1).astype(np.int64)
    last = np.clip(np.ceil(flat.max(axis=1)), 0, _DRAWN - 1).astype(np.int64)
    wide, tall = (last - first + 1).T
    # Big triangles a band of rows at a time, small ones many together
    bands = np.maximum(1, np.ceil(wide * tall / _AT_ONCE)).astype(np.int64)
    which = np.repeat(np.arange(len(flat)), bands)
    band = np.arange(len(which)) - np.repeat(np.cumsum(bands) - bands, bands)
    rows = np.ceil(tall / bands).astype(np.int64)[which]
    top = first[which, 1] + band * rows
    rows = np.minimum(rows, last[which, 1] + 1 - top)
    which, top, rows = which[rows > 0], top[rows > 0], rows[rows > 0]
    group = np.cumsum(rows * wide[which]) // _AT_ONCE
    for start, end in zip(*_runs(group)):
        _fill(flat, depth, first, wide, which[start:end], top[start:end], rows[start:end], nearest, owner)

    image = np.zeros((_DRAWN * _DRAWN, 4), dtype=np.uint8)
    drawn = owner >= 0
    image[drawn, :3], image[drawn, 3] = colors[owner[drawn]], 255
    return Image.fromarray(image.reshape(_DRAWN, _DRAWN, 4))


def _runs(group: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Where each run of the same number starts and ends."""
    edges = np.flatnonzero(np.diff(group)) + 1
    return np.concatenate([[0], edges]), np.concatenate([edges, [len(group)]])


def _fill(flat, depth, first, wide, which, top, rows, nearest, owner) -> None:
    """Work out which pixels these triangles cover, and keep those nearer than what is there."""
    counts = rows * wide[which]
    each = np.repeat(np.arange(len(which)), counts)
    step = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
    triangle = which[each]
    x = first[triangle, 0] + step % wide[triangle]
    y = top[each] + step // wide[triangle]

    a, b, c = (flat[triangle, corner] for corner in range(3))
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    area = np.where(np.abs(area) < 1e-9, np.nan, area)
    px, py = x + .5, y + .5
    v = ((px - a[:, 0]) * (c[:, 1] - a[:, 1]) - (py - a[:, 1]) * (c[:, 0] - a[:, 0])) / area
    w = ((b[:, 0] - a[:, 0]) * (py - a[:, 1]) - (b[:, 1] - a[:, 1]) * (px - a[:, 0])) / area
    inside = (v >= -1e-6) & (w >= -1e-6) & (v + w <= 1 + 1e-6)
    triangle, v, w = triangle[inside], v[inside], w[inside]
    pixel = (y * _DRAWN + x)[inside]
    z = ((1 - v - w) * depth[triangle, 0] + v * depth[triangle, 1] + w * depth[triangle, 2]).astype(np.float32)
    np.maximum.at(nearest, pixel, z)
    won = nearest[pixel] == z
    owner[pixel[won]] = triangle[won]
