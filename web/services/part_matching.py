"""Telling which part is which when ids can't: by what the parts are called.

Onshape can give a part a new id when its tab is edited, most of all the parts a script
draws. Nothing in here knows about the database or Onshape. To match parts some other way,
add to RULES.
"""
import re
from collections import defaultdict
from typing import Callable, Dict, Iterable, Tuple


def plain_name(name: str) -> str:
    """A name without what a file name may lose or change: spaces, punctuation and capitals."""
    return re.sub(r'[\W_]+', '', name).lower()


def piece_number(name: str) -> str:
    """The number a piece's name starts with, like R02 or L3. Empty if it has none."""
    found = re.match(r'[A-Za-z]{1,3}\d+\b', name.strip())
    return found[0].upper() if found else ''


# Each turns a name into what must be the same. The surest comes first
RULES: Tuple[Callable[[str], str], ...] = (plain_name, piece_number)


def match_by_name(wanted: Dict[str, str], known: Dict[str, Iterable[str]]) -> Dict[str, str]:
    """
    Pair parts with ones already known, by name.

    Never guesses: a rule pairs two only if nothing else on either side fits it.

    Args:
        wanted: The name of each part to find, by its id
        known: The names each known part goes by, by its id

    Returns:
        The id of the known part, by the id of the wanted one. Those with no match are left out
    """
    pairs: Dict[str, str] = {}
    for rule in RULES:
        ours, theirs = defaultdict(set), defaultdict(set)
        for id, name in wanted.items():
            if id not in pairs:
                ours[rule(name)].add(id)
        for id, names in known.items():
            if id not in pairs.values():
                for name in names:
                    theirs[rule(name)].add(id)
        for key in filter(None, ours.keys() & theirs.keys()):
            if len(ours[key]) == len(theirs[key]) == 1:
                pairs[ours[key].pop()] = theirs[key].pop()
    return pairs
