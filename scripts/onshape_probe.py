#!/usr/bin/env python3
"""
Read parts from an Onshape link and print the geometry GPRO would need.

This is the spike for importing from Onshape. It does not touch GPRO's database.
It answers: what do real team parts look like in Onshape's response, and is that
enough to build drill, circle, hexagon and line operations?

Usage:
    python scripts/onshape_probe.py "https://cad.onshape.com/documents/.../w/.../e/..."
    python scripts/onshape_probe.py LINK --part "Side plate"
    python scripts/onshape_probe.py output/onshape/SAVED.json      (no Onshape call)

Needs ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY in .env, from a read-only API key.

One link costs one call from the yearly allowance. The response is saved in
output/onshape/ and used again next time; --refresh asks Onshape again.
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.onshape_geometry import (  # noqa: E402
    TOLERANCE, as_circle, as_hexagon, face_points, flat_faces, read_face, unit, unsupported_edges)
from web.services.errors import ServiceError  # noqa: E402
from web.services.onshape_client import OnshapeClient  # noqa: E402


# --- Getting the data ---

def parse_link(link):
    """The ids and configuration in a link to a Part Studio."""
    url = urlparse(link)
    match = re.match(
        r'^/documents/([0-9a-f]{24})/([wvm])/([0-9a-f]{24})/e/([0-9a-f]{24})/?$', url.path)
    if url.scheme != 'https' or url.hostname != 'cad.onshape.com' or not match:
        sys.exit('Open the Part Studio in Onshape and copy the whole link: '
                 'https://cad.onshape.com/documents/.../w/.../e/...')
    return (*match.groups(), parse_qs(url.query).get('configuration', [''])[0])


# --- What GPRO would make of it ---

def describe(path):
    """The likely GPRO operation for a closed loop, before looking at the tools."""
    circle = as_circle(path)
    if circle:
        (x, y), diameter = circle
        return f'round, diameter {diameter:.4f} at X{x:.4f} Y{y:.4f} -> drill or circle'
    hexagon = as_hexagon(path)
    if hexagon:
        (x, y), size, point_up = hexagon
        return (f'hexagon, {size:.4f} across flats at X{x:.4f} Y{y:.4f} -> '
                + ('hexagon' if point_up else 'line path (not point-up)'))
    odd = unsupported_edges(path)
    return f'path of {len(path)} edges -> line path' + (
        f'; GPRO CANNOT CUT AS DRAWN: {", ".join(odd)}' if odd else '')


def print_edges(path):
    for edge in path:
        text = (f'      {edge["type"]:<8} X{edge["start"][0]:.4f} Y{edge["start"][1]:.4f}'
                f'  to  X{edge["end"][0]:.4f} Y{edge["end"][1]:.4f}')
        if 'center' in edge:
            text += (f'  radius {edge["radius"]:.4f} {edge["direction"]} '
                     f'{math.degrees(edge["sweep"]):.1f} deg')
        print(text)


def print_part(body, face_id):
    properties = body.get('properties') or {}
    material = (properties.get('material') or {})
    print(f'\n=== {properties.get("name") or "(no name)"}   id {body["id"]} ===')
    print(f'Material: {material.get("name") or "not set in Onshape"}')

    planes = flat_faces(body)
    if not planes:
        print('No flat faces: not something GPRO can cut.')
        return
    face = planes[0]
    if face_id:
        face = next((plane for plane in planes if plane['id'] == face_id), None)
        if face is None:
            print(f'No flat face {face_id} on this part.')
            return

    result = read_face(body, face)
    flat, size, thickness = result['flat'], result['size'], result['thickness']
    print(f'Cutting face: {face["id"]} ({"chosen" if face_id else "the largest flat face"}), '
          f'{size[0]:.4f} x {size[1]:.4f}, part is {thickness:.4f} thick behind it')
    for number, loop in enumerate(result['loops'], 1):
        depth = loop['depth']
        through = 'through' if abs(depth - thickness) < TOLERANCE else f'walls go {depth:.4f} deep'
        print(f'\n  {"OUTSIDE" if loop["outer"] else "INSIDE"} loop {number}: {describe(loop["path"])}')
        print(f'      {through}; walls: {", ".join(loop["walls"])}; edges {loop["joined"]}')
        print_edges(loop['path'])

    edges = {edge['id']: edge for edge in body['edges']}
    others = [plane for plane in planes if plane is not face]
    floors = [(flat.depth(face_points(plane, edges)[0]), plane) for plane in others
              if face_points(plane, edges)
              and abs(np.dot(unit(plane['surface']['normal']), flat.normal)) > 0.9999]
    part_way = [(depth, plane) for depth, plane in floors
                if TOLERANCE < depth < thickness - TOLERANCE]
    if part_way:
        print('\n  Flat faces part-way down (pocket, counterbore, or a tube\'s inside wall):')
        for depth, plane in sorted(part_way, key=lambda item: item[0]):
            print(f'      {plane["id"]} at depth {depth:.4f}')
    holed = [plane for plane in others if len(plane.get('loops', [])) > 1]
    if holed:
        print('\n  Other flat faces with holes (see one with --face ID):')
        for plane in holed:
            print(f'      {plane["id"]}: {len(plane["loops"]) - 1} inside loops')


def main():
    parser = argparse.ArgumentParser(
        description='Print the geometry of the parts behind an Onshape link.')
    parser.add_argument('source', help='Onshape Part Studio link, or a saved .json response')
    parser.add_argument('--part', help='Only this part, by name or id')
    parser.add_argument('--face', help='Cut from this face id instead of the largest')
    parser.add_argument('--refresh', action='store_true',
                        help='Ask Onshape again even if a saved response exists')
    args = parser.parse_args()

    if args.source.startswith(('http:', 'https:')):
        ids = parse_link(args.source)
        path = OnshapeClient.body_details_path(*ids)
        print('Asking Onshape (one call).' if args.refresh or not path.exists()
              else 'Using the saved response (no Onshape call). --refresh to ask again.')
        try:
            data = OnshapeClient.body_details(*ids, refresh=args.refresh)
        except ServiceError as error:
            sys.exit(error.message)
    else:
        path = Path(args.source)
        data = json.loads(path.read_text())
    print(f'Response: {path} ({path.stat().st_size / 1024:.0f} KB)')
    print('All sizes below are in inches.')

    bodies = [body for body in data.get('bodies', []) if body.get('type') == 'SOLID']
    if args.part:
        bodies = [body for body in bodies
                  if args.part in (body['id'], (body.get('properties') or {}).get('name'))]
    if not bodies:
        sys.exit('No matching solid parts in this Part Studio.')
    for body in bodies:
        print_part(body, args.face)


if __name__ == '__main__':
    main()
