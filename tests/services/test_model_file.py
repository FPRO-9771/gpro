"""Reading a model someone sent as a file. The slicer, which reads STEP files, is stood in for."""
import numpy as np
import pytest

from scripts.try_slicer import cube
from web.services import model_file
from web.services.errors import InvalidError
from web.services.model_file import read_model
from web.services.print_service import model_size
from web.services.slicer_client import SlicerClient


def as_text(stl):
    """A binary STL as a text one."""
    corners = np.frombuffer(stl, offset=84, dtype=[('v', '<f4', (4, 3)), ('_', '<u2')])['v'][:, 1:]
    return '\n'.join(['solid thing', *(
        'facet normal 0 0 0\n outer loop\n' + ''.join(f'  vertex {x:e} {y} {z}\n' for x, y, z in triangle)
        + ' endloop\nendfacet' for triangle in corners), 'endsolid thing']).encode()


@pytest.mark.parametrize('content', [cube(10), as_text(cube(10)), b'solid' + cube(10)[5:]])
def test_both_kinds_of_stl(content):
    """Some binary ones begin with "solid", as text ones do."""
    assert model_size(read_model(content)) == [10, 10, 10]


@pytest.mark.parametrize('content', [cube(2), as_text(cube(2))])
def test_inches_become_millimeters(content):
    assert model_size(read_model(content, 'in')) == [50.8, 50.8, 50.8]


def test_a_step_file_is_known_by_what_is_in_it(monkeypatch):
    asked = []
    monkeypatch.setattr(SlicerClient, 'convert', staticmethod(lambda step: asked.append(step) or cube(3)))
    step = b'ISO-10303-21;\nHEADER;'
    assert model_size(read_model(step, 'in')) == [3, 3, 3]      # it says its own units
    assert asked == [step]


@pytest.mark.parametrize('content', [
    b'', b'PK\3\4 a 3mf', b'solid empty\nendsolid', cube()[:-1],
    b'solid x\nfacet\nvertex 1 2 3\nvertex 1 2 3\nendfacet', b'solid x vertex a b c vertex 1 2 3 vertex 1 2 3'])
def test_anything_else_is_refused(content):
    with pytest.raises(InvalidError, match='STEP or STL'):
        read_model(content)


def test_too_big(monkeypatch):
    monkeypatch.setattr(model_file, 'MOST_FILE_BYTES', 100)
    with pytest.raises(InvalidError, match='too big'):
        read_model(cube())
