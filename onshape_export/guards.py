"""The checks a part must pass before it can go to Onshape.

They are about Onshape only: a part that fails one may be perfectly good to cut.

To add a guard, write a function that takes the shape and yields a problem for
each thing it finds, mark it ``@guard``, and test it in
tests/onshape_export/test_guards.py. All of them run every time, so someone
sees everything there is to fix at once. Say what is wrong and how to fix it.
"""
from typing import Callable, Dict, Iterator, List, NamedTuple, Optional

from src.constants import JOB_TYPE_DRILL
from onshape_export.shape import Cut, Shape, crosses, crosses_itself, inside, overlapping, touches

ERROR = 'error'         # Blocks the part
WARNING = 'warning'     # Worth a look; doesn't block it


class Problem(NamedTuple):
    """Something a guard found, and the job, operation and point it is about.
    The same fields as GPRO's own validation issues, so a screen can show both."""
    message: str
    severity: str = ERROR
    job_id: Optional[str] = None
    operation_id: Optional[str] = None
    point_id: Optional[str] = None
    guard: Optional[str] = None


GUARDS: List[Callable[[Shape], Iterator[Problem]]] = []


def guard(check_one: Callable[[Shape], Iterator[Problem]]):
    GUARDS.append(check_one)
    return check_one


def check(shape: Shape) -> List[Problem]:
    """Everything every guard has to say, in the order of the list."""
    return [problem._replace(guard=each.__name__) for each in GUARDS for problem in each(shape)]


def blocks(problems: List[Problem]) -> bool:
    return any(problem.severity == ERROR for problem in problems)


def _name(job: Dict, operation: Dict) -> str:
    kind = {'line': 'path'}.get(operation['type'], operation['type'])
    label = f'"{operation["label"]}"' if operation.get('label') else f'A {kind}'
    return f'{label} in job "{job["name"]}"'


def _about(cut: Cut, says: str, severity: str = ERROR) -> Problem:
    return Problem(f'{_name(cut.job, cut.operation)} {says}', severity,
                   cut.job['id'], cut.operation.get('id'))


def _one_each(cuts: List[Cut]) -> List[Cut]:
    """The first cut of each operation, so a row of fifty is one problem."""
    first = {}
    for cut in cuts:
        first.setdefault(id(cut.operation), cut)
    return list(first.values())


# --- The part ---

@guard
def is_not_in_onshape_already(shape):
    if shape.linked_to:
        yield Problem(shape.linked_to)


# --- The stock ---

@guard
def material_is_known(shape):
    if not shape.material:
        yield Problem('No material is set, so the thickness is unknown. Choose the material.')
    elif shape.material.get('form') != 'tube' and not shape.thickness:
        yield Problem(f'{shape.material["display_name"]} has no thickness. Set it in Settings > Materials.')


@guard
def is_flat(shape):
    if (shape.material or {}).get('form') == 'tube':
        yield Problem("Tubes can't go to Onshape yet, only flat sheet.")


# --- The outline ---

@guard
def has_an_outline(shape):
    if not shape.outlines:
        yield Problem('There is no outline, so the edge of the part is unknown. Add a closed cut '
                      'that goes all the way through, with the tool on the outside.')


@guard
def has_only_one_outline(shape):
    if len(shape.outlines) > 1:
        for cut in _one_each(shape.outlines):
            yield _about(cut, 'is one of several cuts that could be the outline. Only one may go all '
                              'the way through with the tool on the outside.')


@guard
def outside_cuts_go_through(shape):
    for cut in _one_each([c for c in shape.cuts if c.side == 'exterior' and c.depth is not None]):
        yield _about(cut, 'keeps its inside but stops part-way, which has no shape to send yet. Cut it '
                          'through, or put the tool on the inside.')


# --- Each cut ---

@guard
def drills_are_chosen(shape):
    for job in shape.part['jobs']:
        if job['job_type'] == JOB_TYPE_DRILL and any(
                cut.job is job and cut.diameter is None for cut in shape.cuts):
            yield Problem(f'Job "{job["name"]}" has no drill, so the size of its holes is unknown. '
                          'Choose the drill.', job_id=job['id'])


@guard
def paths_are_closed(shape):
    for cut in _one_each([c for c in shape.cuts if not c.closed]):
        yield _about(cut, 'is not closed, so it has no inside. End it on the point where it starts.')


@guard
def paths_enclose_something(shape):
    for cut in _one_each([c for c in shape.cuts if c.closed and c.edges is not None]):
        if cut.polygon is None:
            yield _about(cut, 'goes out and back along one line. Give it at least three points.')
        elif crosses_itself(cut):
            yield _about(cut, 'crosses itself, so its inside is not clear.')


@guard
def tool_has_a_side(shape):
    for cut in _one_each([c for c in shape.cuts if c.side == 'none' and c.closed]):
        yield _about(cut, 'is cut on the line, so it is not clear which side is kept. Set the tool to '
                          'the inside or the outside.')


@guard
def paths_can_be_drawn(shape):
    for job, operation, point_id, message in shape.path_problems:
        yield Problem(f'{_name(job, operation)}: {message}', ERROR, job['id'], operation.get('id'), point_id)


# --- Cuts against each other ---

@guard
def cuts_are_inside_the_outline(shape):
    if len(shape.outlines) != 1 or shape.outlines[0].polygon is None:
        return
    outline = shape.outlines[0]
    across = [cut for cut in shape.holes if crosses(cut, outline) or touches(cut, outline)]
    beyond = [cut for cut in shape.holes if cut not in across and not inside(cut, outline)]
    for cut in _one_each(across):
        yield _about(cut, "crosses or touches the outline. Move it inside, or make it part of the outline's path.")
    for cut in _one_each(beyond):
        yield _about(cut, 'is outside the outline.')


@guard
def cuts_do_not_overlap(shape):
    said = set()
    for i, j in overlapping(shape.holes):
        one, other = shape.holes[i], shape.holes[j]
        # A hole in the floor of a pocket, such as a counterbore, is ordinary
        if one.depth != other.depth and not crosses(one, other):
            inner, outer = (one, other) if inside(one, other) else (other, one)
            if outer.depth is not None and (inner.depth is None or inner.depth > outer.depth):
                continue
        pair = (id(one.operation), id(other.operation))
        if pair not in said:
            said.add(pair)
            yield _about(one, f'overlaps {_name(other.job, other.operation)}. They are joined into one '
                              'opening; check that is what you want.', WARNING)
