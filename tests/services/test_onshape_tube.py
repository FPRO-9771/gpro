"""Importing a tube from Onshape, a side at a time, on a made-up tube. Never calls Onshape."""
import math

import pytest

from src.onshape_geometry import tube_shape
from tests.services.test_onshape_service import METRES, Body, slot_end_plate, vector
from web.extensions import db
from web.models import Tool
from web.ops import run_op
from web.ops.core import SOURCE_WEB, OpContext
from web.services.gcode_service import GCodeService
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_service import OnshapeService
from web.services.tube_service import TubeService

LENGTH = 6.0


class Tube:
    """A tube along X: 1 thick in Y and 2 in Z, so the wide sides face along Y.
    ``hole('+y', x, across)`` drills one wall of the side that faces that way."""

    def __init__(self, wall=0.125):
        self.size, self.wall, self.edges, self.faces = {1: 1.0, 2: 2.0}, wall, [], []
        self.rims = {}   # the loops holes add to each flat face, by (axis, where)

    @staticmethod
    def point(axis, where, x, across):
        point = [x, 0.0, 0.0]
        point[axis], point[3 - axis] = where, across
        return point

    def edge(self, kind, points, **curve):
        self.edges.append({
            'id': f'E{len(self.edges)}', 'curve': {'type': kind, **curve},
            'geometry': {name: vector(*point) for name, point in zip(
                ('startPoint', 'quarterPoint', 'midPoint', 'endPoint'), points)}})
        return self.edges[-1]['id']

    def rectangle(self, axis, where, low, high):
        corners = [self.point(axis, where, x, across)
                   for x, across in ((0, low), (LENGTH, low), (LENGTH, high), (0, high))]
        return Body.loop([
            self.edge('LINE', [[a[i] + (b[i] - a[i]) * f for i in range(3)] for f in (0, .25, .5, 1)])
            for a, b in zip(corners, corners[1:] + corners[:1])], outer=True)

    def circle(self, axis, where, x, across, radius):
        points = [self.point(axis, where, x + radius * math.cos(angle), across + radius * math.sin(angle))
                  for angle in (0, math.pi / 2, math.pi, math.tau)]
        return Body.loop([self.edge('CIRCLE', points, origin=vector(*self.point(axis, where, x, across)),
                                    radius=radius * METRES)])

    def hole(self, side, x, across, diameter=0.125):
        axis = 'xyz'.index(side[1])
        outside = self.size[axis] if side[0] == '+' else 0.0
        inside = outside - self.wall if side[0] == '+' else self.wall
        rims = [self.circle(axis, where, x, across, diameter / 2) for where in (outside, inside)]
        self.faces.append({'id': f'F{len(self.faces)}', 'area': 1e-5, 'loops': rims,
                           'surface': {'type': 'CYLINDER'}})
        for where, rim in zip((outside, inside), rims):
            self.rims.setdefault((axis, where), []).append(rim)
        return self

    def build(self):
        for axis in (1, 2):
            other = self.size[3 - axis]
            normal = [0, 0, 0]
            normal[axis] = 1
            for where, low, high in ((0.0, 0, other), (self.size[axis], 0, other),
                                     (self.wall, self.wall, other - self.wall),
                                     (self.size[axis] - self.wall, self.wall, other - self.wall)):
                self.faces.append({
                    'id': f'F{len(self.faces)}', 'area': LENGTH * (high - low) * METRES ** 2,
                    'loops': [self.rectangle(axis, where, low, high)] + self.rims.get((axis, where), []),
                    'surface': {'type': 'PLANE', 'origin': vector(*self.point(axis, where, 0, 0)),
                                'normal': vector(*normal, scale=1)}})
        return {'id': 'JHD', 'type': 'SOLID', 'edges': self.edges, 'faces': self.faces}


@pytest.fixture
def tools(app, sample_tube_material):
    db.session.add_all([
        Tool(tool_type='drill', size=0.125, description='1/8" drill'),
        Tool(tool_type='end_mill_1flute', size=0.125, description='1/8" mill')])
    db.session.commit()


def plan(tube):
    body = tube.build()
    return OnshapeService._tube_plan(body, tube_shape(body), None)


def holes(planned, side):
    """Where a side's planned holes are, as (x, y)."""
    return sorted(
        (shape[0], shape[1]) for job in planned['jobs'] if job['tube_side'] == side
        for operation in job['operations']
        for _, shape in GCodeService.operation_shapes({**operation, 'points': [
            {'id': None, **point} for point in operation['points']]}))


def test_a_tube_is_told_from_a_plate():
    body = Body()
    assert tube_shape(body.build(slot_end_plate(body))) is None

    shape = tube_shape(Tube().build())

    assert sorted(shape['size']) == pytest.approx([1.0, 2.0])
    assert (shape['length'], shape['wall']) == pytest.approx((LENGTH, 0.125))


def test_each_side_is_read_by_itself_one_wall_deep(tools):
    """The wide side with the most in it is side 1, and its other wide side is 3."""
    planned = plan(Tube().hole('-y', 1, 0.5).hole('-y', 1, 1.0).hole('-y', 1, 1.5)
                   .hole('+y', 1, 0.5).hole('+y', 2, 1.5))

    assert [(side['side'], side['width'], side['answer']) for side in planned['tube']['sides']] == [
        (1, 2.0, 'cuts'), (2, 1.0, 'none'), (3, 2.0, 'cuts'), (4, 1.0, 'none')]
    assert planned['material_id'] == 'test_tube_2x1' and planned['can_create']
    assert all(job['job_type'] == 'drill' for job in planned['jobs'])   # Through one wall: drilled
    assert len(holes(planned, 1)) == 3 and len(holes(planned, 3)) == 2


def test_every_side_starts_from_the_same_end_and_from_the_edge_it_shares_with_the_next(tools):
    planned = plan(Tube().hole('-y', 1, 0.5).hole('-y', 1, 1.0).hole('-y', 1, 1.5)
                   .hole('+y', 1, 0.5).hole('+y', 2, 1.5).hole('+z', 3, 0.25))

    narrow = next(side for side in (2, 4) if holes(planned, side))
    (x, y), = holes(planned, narrow)
    # Side 1 faces -Y. The hole in the +Z side is 0.25 from that face: from Y = 0 if side 1
    # comes next (this is side 4), and from the far edge if side 3 does (this is side 2)
    assert y == pytest.approx(0.25 if narrow == 4 else 0.75)
    assert (holes(planned, 1)[0][0], x) in [pytest.approx((1, 3)), pytest.approx((LENGTH - 1, LENGTH - 3))]


def test_an_opposite_side_that_matches_is_the_same(tools):
    """Holes in line through the tube: once on side 1, and side 3 is its mirror."""
    planned = plan(Tube().hole('-y', 1, 0.5).hole('+y', 1, 0.5).hole('-y', 4, 1.25).hole('+y', 4, 1.25)
                   .hole('+z', 3, 0.5))

    answers = {side['side']: side['answer'] for side in planned['tube']['sides']}
    assert (answers[1], answers[3]) == ('cuts', 'same')
    assert sorted((answers[2], answers[4])) == ['cuts', 'none']
    assert not holes(planned, 3)


def test_a_tube_gpro_has_no_material_for_is_said_so(app):
    planned = plan(Tube().hole('-y', 1, 0.5))

    assert not planned['can_create'] and planned['materials'] == []
    assert 'GPRO has no tube that size' in planned['notes'][0]


def test_an_imported_tube_has_its_length_sides_and_gcode(tools, monkeypatch, tmp_path,
                                                         machine_settings, general_settings):
    tube = Tube().hole('-y', 1, 0.5).hole('+y', 1, 0.5).hole('+z', 3, 0.5)
    data = {'bodies': [tube.build()]}
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    OnshapeLibrary._save('tree.json', {
        'refreshed_at': 'today', 'hidden': [], 'folders': {}, 'documents': {
            'd': {'name': 'Robot', 'parent': None, 'workspace_id': 'w', 'modified_at': None}}})
    OnshapeLibrary._save('document-d.json', {'loaded_at': 'today', 'parts': [{
        'id': 'e.JHD', 'document': 'Robot', 'document_id': 'd', 'workspace_id': 'w',
        'element_id': 'e', 'part_id': 'JHD', 'studio': 'Rail', 'name': 'Part 1', 'material': None}]})
    monkeypatch.setattr(OnshapeClient, 'body_details', staticmethod(lambda *a, **k: data))
    run_op('create_season', {'name': '2027'}, OpContext(source=SOURCE_WEB))

    part = OnshapeService.create_part('e.JHD', 'Rail', 'Drivetrain', 'test_tube_2x1',
                                      cut_to_length=False)

    assert part.working_length == LENGTH
    answers = [side['answer'] for side in TubeService.sides(part)]
    assert answers[0] == 'cuts' and answers[2] == 'same' and sorted(answers[1::2]) == ['cuts', 'none']
    run = TubeService.run_jobs(part)
    assert [job.tube_side for job in run] == sorted(job.tube_side for job in run) and len(run) == 3
    assert all(not GCodeService.validate(job) for job in run)
    first, mirrored = (next(job for job in run if job.tube_side == side) for side in (1, 3))
    y = first.operations[0]['points'][0]['y']
    assert mirrored.operations[0]['points'][0]['y'] == pytest.approx(2.0 - y)
    # It lies along Y, so across the face is X, from the far edge
    assert f'X{y:.4f}' in GCodeService.generate(mirrored).main_gcode


def test_a_tube_is_cut_to_length_unless_the_stock_already_is(tools, monkeypatch, tmp_path):
    """Stock is longer than the part, so the far end is cut: on every side but
    the one that gets its cuts from its opposite."""
    tube = Tube().hole('-y', 1, 0.5).hole('+y', 1, 0.5).hole('+z', 3, 0.5)
    data = {'bodies': [tube.build()]}
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    OnshapeLibrary._save('tree.json', {
        'refreshed_at': 'today', 'hidden': [], 'folders': {}, 'documents': {
            'd': {'name': 'Robot', 'parent': None, 'workspace_id': 'w', 'modified_at': None}}})
    OnshapeLibrary._save('document-d.json', {'loaded_at': 'today', 'parts': [{
        'id': 'e.JHD', 'document': 'Robot', 'document_id': 'd', 'workspace_id': 'w',
        'element_id': 'e', 'part_id': 'JHD', 'studio': 'Rail', 'name': 'Part 1', 'material': None}]})
    monkeypatch.setattr(OnshapeClient, 'body_details', staticmethod(lambda *a, **k: data))
    run_op('create_season', {'name': '2027'}, OpContext(source=SOURCE_WEB))

    db.session.add(Tool(tool_type='end_mill_2flute', size=0.25, description='1/4" mill'))
    db.session.commit()

    part = OnshapeService.create_part('e.JHD', 'Rail', 'Drivetrain', 'test_tube_2x1')

    cuts = [job for job in part.jobs if job.job_type == 'cut']
    assert [side['answer'] for side in TubeService.sides(part)].count('same') == 1
    assert len(cuts) == 3 and all(job.operations[0]['label'] == 'Cut off at 6"' for job in cuts)
    assert all(job.operations[0]['points'][0]['x'] == LENGTH for job in cuts)
    assert len({job.tube_side for job in TubeService.run_jobs(part) if job.job_type == 'cut'}) == 4
