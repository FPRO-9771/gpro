"""The picture in a print file."""
import io
import zipfile

import numpy as np
import pytest
from PIL import Image

from web.services import print_picture
from web.services.print_picture import SIZE, SMALL, add_picture

CORNERS = [(x, y, z) for x in (0, 10) for y in (0, 10) for z in (0, 10)]
FACES = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
         (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]


def print_file(*places):
    """As OrcaSlicer writes one: a cube in a file of its own, put on the plate at ``places``."""
    mesh = ''.join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in CORNERS) + ''.join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in FACES)
    items = ''.join(f'<item objectid="2" transform="1 0 0 0 1 0 0 0 1 {x} {y} 0"/>' for x, y in places)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as made:
        made.writestr('3D/Objects/part.model', f'<object id="1" type="model">{mesh}</object>')
        made.writestr('3D/3dmodel.model', '<object id="2" type="model"><component '
                      f'p:path="/3D/Objects/part.model" objectid="1"/></object><build>{items}</build>')
        made.writestr('_rels/.rels', '<Relationships>\n</Relationships>')
        made.writestr('Metadata/model_settings.config', '  <plate>\n    <model_instance>\n')
        made.writestr('Metadata/plate_1.gcode', 'G28')
    return out.getvalue()


def test_the_picture_goes_in_and_the_print_stays_as_it_was():
    changed, picture = add_picture(print_file((0, 0)))
    with zipfile.ZipFile(io.BytesIO(changed)) as made:
        assert made.read('Metadata/plate_1.gcode') == b'G28'
        assert made.read('Metadata/plate_1.png') == picture
        assert Image.open(io.BytesIO(made.read('Metadata/plate_1_small.png'))).size == (SMALL, SMALL)
        assert made.read('_rels/.rels').count(b'/Metadata/plate_1') == 3
        assert b'thumbnail_file' in made.read('Metadata/model_settings.config')
        assert len(made.namelist()) == len(set(made.namelist()))
    assert Image.open(io.BytesIO(picture)).size == (SIZE, SIZE)


def test_every_copy_is_drawn():
    def gap(*places):
        """Whether there is empty space between shapes, on the middle row."""
        alpha = np.asarray(Image.open(io.BytesIO(add_picture(print_file(*places))[1])))[:, :, 3] > 128
        return np.diff(np.flatnonzero(alpha.any(axis=0))).max() > 1
    assert not gap((0, 0))
    assert gap((0, 0), (40, 40))


@pytest.mark.parametrize('content', [b'not a zip', print_file()])
def test_nothing_to_draw(content):
    with pytest.raises(ValueError):
        add_picture(content)


def test_a_plate_with_too_much_on_it_is_not_drawn(monkeypatch):
    monkeypatch.setattr(print_picture, 'MOST_TRIANGLES', len(FACES) * 2)
    add_picture(print_file((0, 0), (40, 40)))
    with pytest.raises(ValueError, match='too detailed'):
        add_picture(print_file((0, 0), (40, 40), (80, 80)))
