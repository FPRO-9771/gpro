"""Parts as plain data, the way get_part, get_material and list_tools return them."""
from onshape_export import export_part
from onshape_export.guards import check
from onshape_export.shape import read_shape
from tests import factories as f

SHEET = {'id': 'sheet', 'display_name': 'Sheet', 'form': 'sheet', 'thickness': 0.25}
TUBE = {'id': 'tube', 'display_name': 'Tube', 'form': 'tube', 'thickness': None,
        'outer_width': 2.0, 'outer_height': 1.0, 'wall_thickness': 0.125}
TOOLS = [{'id': 1, 'size': 0.201, 'size_unit': 'in'}, {'id': 2, 'size': 0.125, 'size_unit': 'in'},
         {'id': 3, 'size': 5.0, 'size_unit': 'mm'}]


def job(job_type, *operations, tool_id=None, name='Job'):
    return {'id': f'{job_type}-{name}', 'name': name, 'job_type': job_type, 'tool_id': tool_id,
            'operations': f.stored(list(operations), job_type)}


def cuts(*operations, **more):
    return job('cut', *operations, tool_id=2, **more)


def drills(*points, tool_id=1, **more):
    return job('drill', f.drill(*points), tool_id=tool_id, **more)


def outline(width=6.0, height=4.0, radius=None, x=0.5, y=0.5, **settings):
    """A plate's edge, with its bottom left away from 0,0 as real parts have it."""
    corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height), (x, y)]
    return f.line(*[f.straight(*corner, None if i == 0 else radius) for i, corner in enumerate(corners)],
                  **{'compensation': 'exterior', **settings})


def part(*jobs):
    return {'id': 'part', 'name': 'Plate', 'jobs': list(jobs)}


def on_side(side, made):
    """A job, put on a side of a tube."""
    return {**made, 'id': f'{made["id"]}-{side}', 'tube_side': side}


def tube(*jobs, length=12.0, **answers):
    """A 2 x 1 tube part. Sides with jobs have their own cuts; say the rest:
    ``tube(job, side3='same')``. A side not said has no cuts."""
    used = {made.get('tube_side') or 1 for made in jobs}
    sides = [{'side': side, 'answer': 'cuts' if side in used else answers.get(f'side{side}', 'none')}
             for side in (1, 2, 3, 4)]
    return {'id': 'part', 'name': 'Tube', 'jobs': list(jobs), 'working_length': length,
            'tube_sides': sides}


def cut_off(x, across, keep='start'):
    """The cut GPRO's Cut Off puts across one side."""
    return f.line(f.straight(x, 0), f.straight(x, across),
                  compensation='exterior' if keep == 'start' else 'interior')


def tube_found(made):
    return {problem.guard: problem for problem in check(read_shape(made, TUBE, TOOLS))}


def read(*jobs, material=SHEET):
    return read_shape(part(*jobs), material, TOOLS)


def found(*jobs, material=SHEET):
    """{guard name: problem} for a part."""
    return {problem.guard: problem for problem in check(read(*jobs, material=material))}


def export(*jobs, material=SHEET):
    return export_part(part(*jobs), material, TOOLS)
