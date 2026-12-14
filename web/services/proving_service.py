"""The proving set: small jobs that between them use everything the engine can write.

A "Proving" part is an ordinary part, made here with one job per kind of cut.
Its programs are what is proved on paper (tests/src/test_proving_set.py) and
then at the machine (plans/machine-control/10-proving-gcode.md). Because it is
made of ordinary jobs, it is the real pipeline that is proved.

Every job fits a small piece of scrap and takes a minute or two. All but one
name their own lead-in, so they are the same whatever the shop's settings
are. "Shop lead-in, with a hold" follows Settings > General, and is set back
from the edges of the scrap to leave room for a ramp.
"""
from typing import Dict, List

from src.constants import JOB_TYPE_CUT, JOB_TYPE_DRILL, MATERIAL_FORM_TUBE
from src.utils.multipass import get_material_depth
from web.models import Material, Part
from web.services.errors import NotFoundError
from web.services.job_service import JobService
from web.services.part_service import PartService
from web.services.settings_service import SettingsService

CATEGORY = 'Proving'
TUBE_LENGTH = 6.0

# Every way in to a cut, as a job is named and as the operation stores it
_LEAD_INS = (('Trace', 'trace'), ('Ramp', 'ramp'), ('Plunge', 'none'))
_OPEN_PATH = ((0.5, 0.5), (2.0, 0.5), (2.0, 1.5))
_SHARP_CORNERS = ((0.5, 0.5), (1.5, 0.5), (0.7, 1.1), (1.7, 1.1), (0.9, 1.7))
_SQUARE = ((1.0, 1.0), (2.0, 1.0), (2.0, 2.0), (1.0, 2.0), (1.0, 1.0))


def _single(x: float, y: float) -> Dict:
    return {'type': 'single', 'x': x, 'y': y}


def _row(x: float, y: float, spacing: float, count: int, axis: str = 'x+') -> Dict:
    return {'type': 'linear', 'x': x, 'y': y, 'axis': axis, 'spacing': spacing, 'count': count}


def _lead_in(lead_in_type: str) -> Dict:
    return {'type': lead_in_type, 'approach_angle': 90}


def _path(points, **settings) -> Dict:
    return {'type': 'line', **settings,
            'points': [{'type': 'straight', 'x': x, 'y': y} for x, y in points]}


def _rounded_rectangle() -> Dict:
    """A closed path of four straight sides and four quarter-circle corners."""
    def straight(x, y):
        return {'type': 'straight', 'x': x, 'y': y}

    def corner(x, y, center_x, center_y):
        return {'type': 'arc', 'x': x, 'y': y, 'center_x': center_x, 'center_y': center_y,
                'direction': 'ccw'}

    return {'type': 'line', 'label': 'Rounded rectangle', 'lead_in': _lead_in('trace'), 'points': [
        straight(0.75, 0.5), straight(1.75, 0.5), corner(2.0, 0.75, 1.75, 0.75),
        straight(2.0, 1.25), corner(1.75, 1.5, 1.75, 1.25),
        straight(0.75, 1.5), corner(0.5, 1.25, 0.75, 1.25),
        straight(0.5, 0.75), corner(0.75, 0.5, 0.75, 0.75),
    ]}


class ProvingService:
    """The proving set, and making a part of it."""

    @staticmethod
    def jobs(material: Material) -> List[Dict]:
        """
        The jobs of the proving set for a material, in the order they are
        run: each a dict of name, job_type and operations (as the operations
        schema takes them), with the tube fields for tube stock.

        Sheet stock gets every kind of cut. Tube stock gets a drill job and
        a cut job on each face, sized to the face.
        """
        if material.form == MATERIAL_FORM_TUBE:
            return ProvingService._tube_jobs(material)
        return ProvingService._sheet_jobs(material)

    @staticmethod
    def _sheet_jobs(material: Material) -> List[Dict]:
        def cut(name: str, *operations: Dict) -> Dict:
            return {'name': name, 'job_type': JOB_TYPE_CUT, 'operations': list(operations)}

        jobs = [{
            'name': 'Drilled holes', 'job_type': JOB_TYPE_DRILL,
            'operations': [{'type': 'drill', 'label': 'A row, a grid and one more', 'points': [
                _row(0.5, 0.5, 0.5, 4),
                {'type': 'grid', 'x': 0.5, 'y': 1.0, 'x_spacing': 0.5, 'y_spacing': 0.5,
                 'x_count': 3, 'y_count': 2},
                _row(2.5, 1.0, 0.5, 2, axis='y+'),
                _single(2.5, 0.5),
            ]}],
        }]

        for label, lead_in_type in _LEAD_INS:
            jobs.append(cut(f'Circle, {label}', {
                'type': 'circle', 'diameter': 1.0, 'lead_in': _lead_in(lead_in_type),
                'points': [_single(1.25, 1.25)]}))
        for label, lead_in_type in _LEAD_INS:
            jobs.append(cut(f'Hexagon, {label}', {
                'type': 'hexagon', 'flat_to_flat': 0.875, 'lead_in': _lead_in(lead_in_type),
                'points': [_single(1.25, 1.25)]}))
        for label, lead_in_type in _LEAD_INS:
            jobs.append(cut(f'Open path, {label}', _path(_OPEN_PATH, lead_in=_lead_in(lead_in_type))))

        jobs.append(cut('Closed path with arcs, Trace', _rounded_rectangle()))
        jobs.append(cut('Sharp corners', _path(_SHARP_CORNERS, lead_in=_lead_in('trace'))))
        trace = _lead_in('trace')
        jobs.append(cut(
            'Inside and outside',
            {'type': 'circle', 'label': 'Disc kept', 'diameter': 0.75, 'compensation': 'exterior',
             'lead_in': trace, 'points': [_single(3.5, 1.5)]},
            {'type': 'hexagon', 'label': 'Hexagon kept', 'flat_to_flat': 0.75,
             'compensation': 'exterior', 'lead_in': trace, 'points': [_single(5.0, 1.5)]},
            _path(_SQUARE, label='Square hole', compensation='interior', lead_in=trace),
            _path([(x + 5.5, y) for x, y in _SQUARE], label='Square kept',
                  compensation='exterior', lead_in=trace),
        ))
        jobs.append(cut(
            'Rows of the same cut',
            {'type': 'circle', 'diameter': 0.5, 'lead_in': trace,
             'points': [_row(0.75, 0.75, 0.875, 3)]},
            {'type': 'hexagon', 'flat_to_flat': 0.5, 'lead_in': trace,
             'points': [_row(0.75, 1.75, 0.875, 3)]},
            _path([(0.5, 2.5), (1.0, 2.5), (1.0, 3.0)], lead_in=trace,
                  pattern={'axis': 'x+', 'spacing': 0.875, 'count': 3}),
        ))
        jobs.append(cut('Pocket, part way down', {
            'type': 'circle', 'label': 'Counterbore', 'diameter': 1.0, 'lead_in': trace,
            'depth': round(get_material_depth(material) / 2, 4),
            'points': [_single(1.25, 1.25)]}))
        # No lead-in of its own: cut as Settings > General says. A ramp comes
        # in from the right of the circle, from above and left of the hexagon,
        # and in line with the path, so each has room on that side
        jobs.append(cut(
            'Shop lead-in, with a hold',
            {'type': 'circle', 'diameter': 1.0, 'hold_time': 0.5, 'points': [_single(1.0, 1.0)]},
            {'type': 'hexagon', 'flat_to_flat': 0.875, 'hold_time': 0.5,
             'points': [_single(6.5, 1.0)]},
            _path([(2.5, 3.5), (4.0, 3.5), (4.0, 4.5)], hold_time=0.5),
        ))
        return jobs

    @staticmethod
    def _tube_jobs(material: Material) -> List[Dict]:
        jobs = []
        for face, across in (('wide', material.outer_width), ('narrow', material.outer_height)):
            middle = round(across / 2, 4)
            tube = {'tube_orientation': face, 'tube_axis': 'x', 'tube_void_skip': False}
            jobs.append({
                'name': f'Tube, {face} face, drilled', 'job_type': JOB_TYPE_DRILL, **tube,
                'operations': [{'type': 'drill', 'points': [_row(0.5, middle, 0.5, 4)]}],
            })
            jobs.append({
                'name': f'Tube, {face} face, cut', 'job_type': JOB_TYPE_CUT, **tube,
                'operations': [
                    {'type': 'circle', 'diameter': round(across * 0.5, 4),
                     'lead_in': _lead_in('trace'), 'points': [_single(3.0, middle)]},
                    _path([(4.0, middle), (5.0, middle)], lead_in=_lead_in('trace')),
                ],
            })
        return jobs

    @staticmethod
    def create(material_id: str, drill_tool_id: int, end_mill_tool_id: int,
               jobs: List[Dict]) -> Part:
        """
        Make a proving part in the current season: one job for each of
        ``jobs`` (from ProvingService.jobs, with its operations validated),
        drill jobs with the drill and cut jobs with the end mill.
        """
        material = SettingsService.get_material(material_id)
        if not material:
            raise NotFoundError('Material')
        # Before anything is made: a part with half its jobs is no use
        JobService.check_tool(JOB_TYPE_DRILL, drill_tool_id)
        JobService.check_tool(JOB_TYPE_CUT, end_mill_tool_id)
        is_tube = material.form == MATERIAL_FORM_TUBE
        part = PartService.create({
            'name': f'Proving: {material.display_name}',
            'category': CATEGORY,
            'material_id': material.id,
            'working_length': TUBE_LENGTH if is_tube else None,
        })
        for description in jobs:
            is_drill = description['job_type'] == JOB_TYPE_DRILL
            fields = {key: value for key, value in description.items() if key != 'operations'}
            job = JobService.create(part.id, {
                **fields, 'tool_id': drill_tool_id if is_drill else end_mill_tool_id})
            JobService.update(job.id, {'operations': description['operations']})
        return part
