"""Sends a GPRO part to Onshape. Walled off from the rest of GPRO.

    guards.py    the checks a part must pass; add to the list as cases turn up
    shape.py     a part's jobs as a plain shape: closed loops, each with a depth
    features.py  that shape as Onshape's feature JSON
    sender.py    the only file that talks to Onshape

The wall, which tests/onshape_export/test_wall.py enforces:

- This package may use GPRO's code. GPRO's code may not import this package,
  except through one doorway, web/services/onshape_export_service.py.
- It is handed a part as plain data (what the ``get_part`` op returns) and never
  touches the database, so it cannot change a part.

See plans/onshape-json/README.md.
"""
from typing import Dict, List, NamedTuple, Optional

from onshape_export.changes import INCH, Update, clean, plan
from onshape_export.features import bottom_left, plate_features, tube_features
from onshape_export.guards import Problem, blocks, check
from onshape_export.shape import Shape, read_shape


class Export(NamedTuple):
    """problems: everything the guards found, blocking or not.
    features: Onshape's feature JSON in order, or None if a problem blocks it.
    keys, origin: kept with what is sent, for an update (onshape_export/changes.py)."""
    problems: List[Problem]
    features: Optional[List[Dict]]
    keys: Optional[Dict] = None
    origin: Optional[tuple] = None


class ExportedUpdate(NamedTuple):
    """problems, as Export's. update: what to change in Onshape, or None if a problem blocks it."""
    problems: List[Problem]
    update: Optional[Update]


def _origin(shape: Shape) -> tuple:
    return (shape.tube.ends[0], 0.0) if shape.tube else bottom_left(shape.outlines[0])


def export_part(part: Dict, material: Optional[Dict], tools: List[Dict],
                linked_to: Optional[str] = None) -> Export:
    """
    Turn a part into Onshape features.

    Args:
        part: The part with its jobs, as the ``get_part`` op returns it
        material: Its material, as ``get_material`` returns it, or None
        tools: The tool library, as ``list_tools`` returns it
        linked_to: If the part is already in Onshape, words that say where
    """
    shape = read_shape(part, material, tools, linked_to)
    problems = check(shape)
    if blocks(problems):
        return Export(problems, None)
    features, keys = clean(tube_features(shape) if shape.tube else plate_features(shape))
    return Export(problems, features, keys, _origin(shape))


def export_update(part: Dict, material: Optional[Dict], tools: List[Dict], sent: Dict) -> ExportedUpdate:
    """
    What to change in Onshape for a part that is there already.

    Args:
        sent: What was sent last, as onshape_export/changes.py keeps it
    """
    shape = read_shape(part, material, tools)
    problems = check(shape)
    if blocks(problems):
        return ExportedUpdate(problems, None)
    origin, before = _origin(shape), sent['origin']
    if shape.tube:
        # Drawn from its end, so if that moved, what didn't move has
        moved = (origin[0] - before[0]) * INCH if before else 0.0
        return ExportedUpdate(problems, plan(sent, tube_features(shape), origin, (0.0, moved)))
    # A plate that grew to the left keeps its 0,0, so that what is on it stays put in the robot.
    # One that was only moved on the stock is measured from its corner again
    options = [tuple(before), origin] if before else [origin]
    return ExportedUpdate(problems, min(
        (plan(sent, plate_features(shape, place), place) for place in options), key=_upheaval))


def _upheaval(update: Update) -> int:
    """How many entities have a new id or place: the least is what the person changed."""
    return update.disturbed
