"""Writes long_tube.json and short_tube.json: the 2 x 1 x 1/8 in tubes of the 2027 test chassis.

Holes every 1/2 in through both walls, as on the 2026 robot, except that the
three at each end of the narrow faces are #10 clearance for the swerve modules.
"""
import math

from send import save
from onshape_export.features import FRONT, RIGHT, TOP, circle, extrude, polygon, sketch

WIDTH, HEIGHT, WALL = 1.0, 2.0, 0.125
TAP, CLEAR = 0.159, 0.201       # #10-32 tap drill; #10 free fit


def tube(name, length):
    """Along +X from the origin, with Y from -1 to 0 and Z from 0 to 2."""
    count = round(length / 0.5)
    along = [0.25 + 0.5 * i for i in range(count)]
    narrow = [(x, -WIDTH / 2, CLEAR if min(i, count - 1 - i) < 3 else TAP) for i, x in enumerate(along)]
    wide = [(x, z, TAP) for z in (0.5, 1.0, 1.5) for x in along]

    def box(label, inset):
        left, right, low, high = -WIDTH + inset, -inset, inset, HEIGHT - inset
        return polygon(label, [(left, low), (right, low), (right, high), (left, high)])

    def holes(places):
        return [entity for i, (x, y, size) in enumerate(places) for entity in circle(f'hole{i}', x, y, size)]

    section = WIDTH * HEIGHT - (WIDTH - 2 * WALL) * (HEIGHT - 2 * WALL)
    volume = section * length - 2 * WALL * sum(math.pi * size ** 2 / 4 for *_, size in narrow + wide)
    save(name.lower().replace(' ', '_') + '.json', name, [
        sketch('Tube section', RIGHT, box('outside', 0) + box('inside', WALL)),
        extrude('Tube', 'Tube section', length),
        sketch('Narrow face holes', TOP, holes(narrow)),
        extrude('Drill narrow faces', 'Narrow face holes', HEIGHT, remove=True),
        sketch('Wide face holes', FRONT, holes(wide)),
        extrude('Drill wide faces', 'Wide face holes', WIDTH, remove=True)], round(volume, 5))


tube('Long tube', 21.5)
tube('Short tube', 16.0)
