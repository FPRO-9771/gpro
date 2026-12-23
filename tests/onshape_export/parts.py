"""Parts as plain data, the way get_part, get_material and list_tools return them."""
from onshape_export import export_part
from onshape_export.guards import check
from onshape_export.shape import read_shape
from tests import factories as f

SHEET = {'id': 'sheet', 'display_name': 'Sheet', 'form': 'sheet', 'thickness': 0.25}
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


def read(*jobs, material=SHEET):
    return read_shape(part(*jobs), material, TOOLS)


def found(*jobs, material=SHEET):
    """{guard name: problem} for a part."""
    return {problem.guard: problem for problem in check(read(*jobs, material=material))}


def export(*jobs, material=SHEET):
    return export_part(part(*jobs), material, TOOLS)
