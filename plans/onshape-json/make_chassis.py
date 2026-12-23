"""Writes chassis.json: the 2027 test chassis, four tubes and four WCP X2St swerve modules.

    python make_chassis.py --long "<Part Studio URL>" --short "<Part Studio URL>"
    python send.py chassis.json --to "<Assembly URL>"

The frame is X 0 to 30, Y 0 to 24.5, with the floor at Z 0. The tubes' tabs must be
in the assembly's own document. The modules come from WCP's public one.
"""
import argparse
import json

from send import TAB_URL
from shapes import INCH

# WCP's "Swerve X2S" document, version V5. The styles are options of its one assembly
MODULE = {'documentId': '239aac9f60909c31b7ba2e71', 'versionId': '2dd666bf1c7c7b023c01e18b',
          'elementId': 'b8a702a8d05a9eed0e424dcd', 'isAssembly': True, 'isWholePartStudio': False}
STYLE = 'List_pvzRJJwQgdgTPT=Swerve_X2St__{}_;List_fm8tW3Fl5ciyPW=Molded_Wheel__High_Grip__Simplified_'
TURNS = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}     # cos, sin
TUBE_Z = 3.375      # top of the module's lower plate; the upper one is 2 in above it


def place(instance, x, y, z=0.0, turn=0):
    """One instance turned about Z, then moved. A 4 x 4 matrix by rows, in metres."""
    cos, sin = TURNS[turn]
    return {'instances': [instance], 'transform': [
        cos, -sin, 0, x * INCH, sin, cos, 0, y * INCH, 0, 0, 1, z * INCH, 0, 0, 0, 1]}


def tube(url):
    document, _, element = TAB_URL.match(url).groups()
    # JHD is the id Onshape gives the first part made in a tab by a sketch and an extrude
    return {'documentId': document, 'elementId': element, 'partId': 'JHD',
            'isAssembly': False, 'isWholePartStudio': False}


def module(hand):
    return {**MODULE, 'configuration': STYLE.format(hand)}


parser = argparse.ArgumentParser(description='Write chassis.json.')
parser.add_argument('--long', required=True, help='URL of the long tube tab')
parser.add_argument('--short', required=True, help='URL of the short tube tab')
args = parser.parse_args()

# A module's origin is under its wheel, 2 in from each outside edge
groups = [
    place(tube(args.long), 4.25, 1, TUBE_Z), place(tube(args.long), 4.25, 24.5, TUBE_Z),
    place(tube(args.short), 0, 4.25, TUBE_Z, 90), place(tube(args.short), 29, 4.25, TUBE_Z, 90),
    place(module('Right'), 2, 2, turn=90), place(module('Right'), 28, 22.5, turn=270),
    place(module('Left'), 2, 22.5), place(module('Left'), 28, 2, turn=180)]
with open('chassis.json', 'w') as f:
    json.dump({'transformGroups': groups}, f, indent=1)
