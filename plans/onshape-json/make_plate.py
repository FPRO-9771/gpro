"""Writes test_plate.json: a 6 x 4 x 1/4 in plate with holes, a bore and a hexagon."""
import math

from send import save
from onshape_export.features import TOP, arc, circle, extrude, line, polygon, sketch

W, H, T, R = 6.0, 4.0, 0.25, 0.5
HOLES = [(0.5, 0.5), (5.5, 0.5), (5.5, 3.5), (0.5, 3.5)]
DRILL, BORE, HEX = 0.196, 1.125, 0.5

# Straight sides and rounded corners, counterclockwise from the bottom left
CORNERS = [((W - R, 0), (W, R), (W - R, R)), ((W, H - R), (W - R, H), (W - R, H - R)),
           ((R, H), (0, H - R), (R, H - R)), ((0, R), (R, 0), (R, R))]
entities = []
for i, (start, end, center) in enumerate(CORNERS):
    entities += line(f'side{i}', CORNERS[i - 1][1], start) + arc(f'corner{i}', start, end, center)
for i, (x, y) in enumerate(HOLES):
    entities += circle(f'hole{i}', x, y, DRILL)
entities += circle('bore', 3.0, 2.0, BORE)
entities += polygon('hex', [
    (4.5 + HEX / math.sqrt(3) * math.cos(math.radians(90 + 60 * i)),
     2.0 + HEX / math.sqrt(3) * math.sin(math.radians(90 + 60 * i))) for i in range(6)])

area = (W * H - (4 - math.pi) * R * R - 4 * math.pi * (DRILL / 2) ** 2
        - math.pi * (BORE / 2) ** 2 - HEX ** 2 * math.sqrt(3) / 2)
save('test_plate.json', 'JSON test plate',
     [sketch('Plate sketch', TOP, entities), extrude('Plate', 'Plate sketch', T)], round(area * T, 5))
