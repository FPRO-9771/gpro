"""The rough Onshape import: geometry and mapping, on a made-up part. Never calls Onshape."""
import math

import pytest

from src.onshape_geometry import as_circle, flat_faces, read_face
from web.models import OnshapeLink, Part, Tool
from web.extensions import db
from web.ops import run_op
from web.ops.core import SOURCE_WEB, OpContext
from web.services.gcode_service import GCodeService
from web.services.onshape_client import OnshapeClient
from web.services.onshape_library import OnshapeLibrary
from web.services.onshape_link_service import OnshapeLinkService
from web.services.onshape_service import OnshapeService
from web.services.part_service import PartService
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService

METRES = 0.0254


def add_project(season):
    """A season, and a project in it."""
    return ProjectService.create('Robot', SettingsService.create_season(season).id)


def vector(x, y, z=0.0, scale=METRES):
    return {'x': x * scale, 'y': y * scale, 'z': z * scale}


class Body:
    """A plate standing on z=0: build(outline, holes) in inches."""

    def __init__(self, thickness=0.125):
        self.t, self.edges, self.faces = thickness, [], []

    def edge(self, kind, at, **curve):
        self.edges.append({
            'id': f'E{len(self.edges)}', 'curve': {'type': kind, **curve},
            'geometry': {name: vector(*at(fraction)) for name, fraction in (
                ('startPoint', 0), ('quarterPoint', .25), ('midPoint', .5), ('endPoint', 1))}})
        return self.edges[-1]['id']

    def line(self, a, b, z):
        return self.edge('LINE', lambda f: (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, z))

    def arc(self, c, r, start, end, z):
        def at(f):
            angle = start + (end - start) * f
            return c[0] + r * math.cos(angle), c[1] + r * math.sin(angle), z
        return self.edge('CIRCLE', at, origin=vector(*c, z), radius=r * METRES)

    @staticmethod
    def loop(ids, outer=False):
        return {'isOuter': outer, 'coedges': [{'edgeId': i, 'orientation': True} for i in ids]}

    def face(self, kind, loops, area, z=0.0):
        self.faces.append({'id': f'F{len(self.faces)}', 'area': area, 'loops': loops, 'surface': {
            'type': kind, 'origin': vector(0, 0, z), 'normal': vector(0, 0, 1, 1)}})

    def build(self, outline, holes=()):
        """``outline(z)`` gives edge ids; holes are (centre, diameter, depth or None)."""
        top, bottom = [self.loop(outline(self.t), True)], [self.loop(outline(0), True)]
        self.face('PLANE', [top[0], bottom[0]], .1)
        for centre, diameter, depth in holes:
            floor = 0 if depth is None else self.t - depth
            rims = [self.loop([self.arc(centre, diameter / 2, 0, math.tau, z)])
                    for z in (self.t, floor)]
            self.face('CYLINDER', rims, .01)
            top.append(rims[0])
            if depth is None:
                bottom.append(rims[1])
        self.face('PLANE', top, 9, self.t)
        self.face('PLANE', bottom, 8, 0)
        return {'id': 'JHD', 'type': 'SOLID', 'edges': self.edges, 'faces': self.faces}


def slot_end_plate(body):
    """3 wide straight sides and one half-circle end, with an awkward radius."""
    r = 1.18757
    return lambda z: [body.line((0, 0), (3, 0), z),
                      body.arc((3, r), r, -math.pi / 2, math.pi / 2, z),
                      body.line((3, 2 * r), (0, 2 * r), z), body.line((0, 2 * r), (0, 0), z)]


@pytest.fixture
def library(app, sample_material, monkeypatch, tmp_path):
    """One plate in the library: a drill-size hole, a milled hole and a counterbore."""
    db.session.add_all([
        Tool(tool_type='drill', size=0.125, description='1/8" drill'),
        Tool(tool_type='end_mill_1flute', size=0.125, description='1/8" mill')])
    db.session.commit()
    body = Body()
    data = {'bodies': [body.build(slot_end_plate(body), [
        ((.5, .5), .125, None), ((1.5, 1.2), .5, None), ((2.5, 1.2), .2, .06)])]}
    monkeypatch.setattr(OnshapeLibrary, 'folder', tmp_path)
    OnshapeLibrary._save('tree.json', {
        'refreshed_at': 'today', 'hidden': [], 'folders': {}, 'documents': {
            'd': {'name': 'Robot', 'parent': None, 'workspace_id': 'w', 'modified_at': None}}})
    OnshapeLibrary._save('document-d.json', {'loaded_at': 'today', 'parts': [{
        'id': 'e.JHD', 'document': 'Robot', 'document_id': 'd', 'workspace_id': 'w',
        'element_id': 'e', 'part_id': 'JHD', 'studio': 'Side Plate', 'name': 'Part 1',
        'material': None}]})
    monkeypatch.setattr(OnshapeClient, 'body_details', staticmethod(lambda *a, **k: data))
    monkeypatch.setattr(OnshapeClient, 'get', staticmethod(
        lambda *a, **k: pytest.fail('called Onshape')))
    return data


def test_face_is_read_in_inches_from_its_bottom_left(library):
    body = library['bodies'][0]
    face = read_face(body, flat_faces(body)[0])
    assert face['thickness'] == pytest.approx(.125)
    assert tuple(face['size']) == pytest.approx((3 + 1.18757, 2 * 1.18757))
    centre, diameter = as_circle(face['loops'][1]['path'])
    assert (*centre, diameter) == pytest.approx((.5, .5, .125))
    assert face['loops'][3]['depth'] == pytest.approx(.06)


def test_holes_are_drilled_or_milled_and_the_outside_is_last(library):
    plan = OnshapeService.read('e.JHD')
    drill, cut = plan['jobs']
    assert [(p['x'], p['y']) for p in drill['operations'][0]['points']] == [(1.0, 1.0)]
    assert [(o['type'], o.get('diameter'), o['depth'], o['compensation'])
            for o in cut['operations']] == [
        ('circle', .2, .06, 'interior'), ('circle', .5, None, 'interior'),
        ('line', None, None, 'exterior')]


def test_imported_part_generates_gcode(library):
    """The half-circle end is the one real parts broke on: its rounded radius was too short."""
    project = add_project('2027')
    part = run_op('import_onshape_part', {
        'id': 'e.JHD', 'project_id': project.id, 'name': 'Side Plate', 'category': 'Shooter',
        'material_id': 'test_aluminum_0125'}, OpContext(source=SOURCE_WEB))
    assert [job.job_type for job in part.jobs] == ['drill', 'cut']
    jobs = PartService.get(part.id).jobs
    assert all(result['valid'] for result in GCodeService.validate_part(jobs))
    assert all(GCodeService.generate(job).main_gcode for job in jobs)


def test_an_imported_part_is_linked_to_where_it_came_from(library):
    web = OpContext(source=SOURCE_WEB, actor='Sam')
    project = add_project('2027')
    wanted = {'id': 'e.JHD', 'project_id': project.id, 'name': 'Plate', 'category': 'Shooter', 'material_id': 'test_aluminum_0125'}
    first, again = (run_op('import_onshape_part', wanted, web) for _ in range(2))
    for part in (first, again):     # The same Onshape part may be imported twice
        link = run_op('get_onshape_link', {'part_id': part.id}, web).link
        assert (link.made_in, link.linked_by, link.finished) == ('onshape', 'Sam', True)
        assert link.url.endswith('/documents/d/w/w/e/e') and link.onshape_part_id == 'JHD'
        assert not link.changed_in_gpro
    check = run_op('check_onshape_upload', {'part_id': first.id}, web)
    assert not check.can_upload and 'already in Onshape' in check.problems[0].message


def test_the_library_shows_what_is_already_in_gpro(library, client, monkeypatch):
    project = add_project('2027')
    pages = '/onshape/document?id=d&fragment=1', '/onshape/', '/onshape/part?id=e.JHD'
    assert not any(b'In GPRO: ' in client.get(url).data for url in pages)

    part = OnshapeService.create_part('e.JHD', 'Left plate', project.id, 'Shooter', 'test_aluminum_0125')
    opens = f'href="/parts/{part.id}"'
    document, folder, plan = (client.get(url).data.decode() for url in pages)
    assert opens in document and 'In GPRO: ' in document and '/onshape/part?' not in document
    assert opens in folder and '/onshape/part?' not in folder      # Robot holds only this part
    assert opens in plan and 'Create Another' in plan
    assert 'https://cad.onshape.com/documents/d/w/w/e/e' in client.get(f'/projects/{project.id}').data.decode()

    OnshapeService.create_part('e.JHD', 'Right plate', project.id, 'Shooter', 'test_aluminum_0125')
    assert '/onshape/part?' in client.get(pages[0]).data.decode()       # Two: it says which


def test_a_document_not_loaded_still_shows_its_gpro_parts(library, client):
    project = add_project('2027')
    (OnshapeLibrary.folder / 'document-d.json').unlink()
    part = PartService.create({'project_id': project.id, 'name': 'Uploaded', 'category': 'Shooter'})
    db.session.add(OnshapeLink(part_id=part.id, document_id='d', workspace_id='w', element_id='new',
                               onshape_part_id='JHD'))
    db.session.commit()
    html = client.get('/onshape/').data.decode()
    assert 'Not loaded yet' in html and f'href="/parts/{part.id}"' in html and 'Load Parts' in html


def test_a_linked_part_missing_from_the_copy_is_still_in_its_document(library, client):
    project = add_project('2027')
    part = PartService.create({'project_id': project.id, 'name': 'Uploaded', 'category': 'Shooter'})
    db.session.add(OnshapeLink(part_id=part.id, document_id='d', workspace_id='w', element_id='new',
                               onshape_part_id='JHD'))
    db.session.commit()
    html = client.get('/onshape/?open=d').data.decode()
    assert f'href="/parts/{part.id}"' in html and '/onshape/part?' in html


def test_search_covers_both_and_shows_a_part_in_both_once(library, client):
    web = OpContext(source=SOURCE_WEB)
    project = add_project('2026')
    PartService.create({'project_id': project.id, 'name': 'Old side plate', 'category': 'Arm'})
    project = add_project('2027')
    client.get(f"/?season={run_op('list_seasons', {}, web).seasons[0].id}")
    found = client.get('/search?q=side plate').data.decode()
    assert 'Old side plate' in found and '/onshape/part?' in found and 'id="part-search"' in found
    piece = client.get('/search?q=side plate&fragment=1').data.decode()
    assert '/onshape/part?' in piece and 'id="part-search"' not in piece

    # Found by its name in Onshape, though GPRO calls it something else
    part = OnshapeService.create_part('e.JHD', 'Left', project.id, 'Shooter', 'test_aluminum_0125')
    found = client.get('/search?q=side plate&fragment=1').data.decode()
    assert f'href="/parts/{part.id}"' in found and '/onshape/part?' not in found
    assert client.get('/search?q= ').headers['Location'] == '/'


def test_an_import_that_fails_leaves_nothing(library, monkeypatch):
    project = add_project('2027')
    monkeypatch.setattr(OnshapeLinkService, 'link_import', staticmethod(lambda *a: 1 / 0))
    with pytest.raises(ZeroDivisionError):
        OnshapeService.create_part('e.JHD', 'Plate', project.id, 'Shooter', 'test_aluminum_0125')
    assert Part.query.count() == 0


def test_a_part_shows_its_size_faces_and_holes(library):
    """The holes through both faces, and the counterbore in one, so the faces differ."""
    plan = run_op('read_onshape_part', {'id': 'e.JHD'}, OpContext(source=SOURCE_WEB))
    assert plan.size == pytest.approx([3 + 1.18757, 2 * 1.18757, .125], abs=.001)
    top, bottom = plan.faces
    assert [(f.kind, f.size, f.depth, f.count, f.drill) for f in top.features] == [
        ('hole', .125, None, 1, '1/8" drill'), ('hole', .2, .06, 1, None), ('hole', .5, None, 1, None)]
    assert len(bottom.features) == 2 and not top.both_sides
    assert top.drawing.count('M ') == 4 and top.drawing.count('A ') == 7    # The end, and two a hole


def test_opposite_faces_that_match_are_shown_once(library):
    library['bodies'][0] = (body := Body()).build(slot_end_plate(body), [((1, 1), .125, None)])
    faces = OnshapeService.read('e.JHD')['faces']
    assert [face['both_sides'] for face in faces] == [True]


def test_a_part_gpro_cannot_import_still_shows_what_it_is(library, client):
    library['bodies'][0] = (body := Body(1.7)).build(slot_end_plate(body), [((1, 1), .5, None)])
    html = client.get('/onshape/part?id=e.JHD').data.decode()
    assert "can't cut this one yet" in html and '1.700"' in html and 'face-drawing' in html
    for face in library['bodies'][0]['faces']:
        face['surface']['type'] = 'CYLINDER'
    html = client.get('/onshape/part?id=e.JHD').data.decode()
    assert 'no flat face' in html and 'face-drawing' not in html and '4.188"' in html


def test_pages_link_to_onshape(library, client):
    tab, document = 'https://cad.onshape.com/documents/d/w/w/e/e', 'https://cad.onshape.com/documents/d/w/w"'
    assert tab in client.get('/onshape/part?id=e.JHD').data.decode()
    assert tab in client.get('/onshape/').data.decode()
    (OnshapeLibrary.folder / 'document-d.json').unlink()
    assert document in client.get('/onshape/').data.decode()


def test_a_curve_gpro_cannot_cut_is_reported(library):
    outline = library['bodies'][0]['faces'][1 + 3]['loops'][0]['coedges'][0]['edgeId']
    next(e for e in library['bodies'][0]['edges'] if e['id'] == outline)['curve']['type'] = 'BCURVE'
    assert any('LEFT OUT' in note for note in OnshapeService.read('e.JHD')['notes'])


def test_pages(library, client, anon_client):
    assert b'Robot' in client.get('/onshape/').data
    assert b'Side Plate' in client.get('/onshape/document?id=d&fragment=1').data
    assert client.get('/onshape/document?id=d').headers['Location'] == '/onshape/?open=d#document-d'
    assert client.get('/onshape/document?id=nope&fragment=1').status_code == 404
    assert anon_client.get('/search?q=side').status_code == 302
    assert b'GPRO will make' in client.get('/onshape/part?id=e.JHD').data
    assert client.get('/onshape/part?id=nope').status_code == 302
    assert client.get('/api/ops/get_onshape_picture?id=../../.env').status_code == 404
    assert anon_client.get('/onshape/').status_code == 302


def drill(size):
    return Tool(tool_type='drill', size=size, description=f'{size}')


@pytest.mark.parametrize('hole, chosen', [
    (.196, .201),     # a little bigger is fine
    (.159, .156),     # a hair smaller is fine
    (.257, None),     # 1/4" is too small for a 1/4" bolt to pass
    (.172, None),
])
def test_drill_choice(hole, chosen):
    found = OnshapeService._drill_for(hole, [drill(s) for s in (.156, .1875, .201, .25)])
    assert (found.size if found else None) == chosen


def test_a_small_hole_with_no_drill_is_still_a_drill_job(library):
    """It is never milled instead, and can't be generated until a drill is chosen."""
    db.session.delete(Tool.query.filter_by(tool_type='drill').one())
    db.session.commit()
    plan = OnshapeService.read('e.JHD')
    assert [(job['job_type'], job['tool_id'] is None) for job in plan['jobs']] == [
        ('drill', True), ('cut', False)]
    assert any('No drill in GPRO suits the 0.125" holes' in note for note in plan['notes'])
    project = add_project('2027')
    part = OnshapeService.create_part('e.JHD', 'Plate', project.id, 'Shooter', 'test_aluminum_0125')
    results = {r['name']: r for r in GCodeService.validate_part(part.jobs)}
    assert 'No drill tool selected' in results['Drill 0.125" (choose a drill)']['errors']
