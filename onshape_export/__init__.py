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

from onshape_export.features import plate_features, tube_features
from onshape_export.guards import Problem, blocks, check
from onshape_export.shape import read_shape


class Export(NamedTuple):
    """problems: everything the guards found, blocking or not.
    features: Onshape's feature JSON in order, or None if a problem blocks it."""
    problems: List[Problem]
    features: Optional[List[Dict]]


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
    return Export(problems, tube_features(shape) if shape.tube else plate_features(shape))
