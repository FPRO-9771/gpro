"""Sends what the make_*.py scripts write to Onshape. See README.md.

    python send.py part.json --to "<Part Studio URL>"        one API call a feature
    python send.py chassis.json --to "<Assembly URL>"        one API call
    ... --check                                              compare the volume (1 more call)

The key comes from ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY, in the environment
or the project's .env. The sending itself is onshape_export/sender.py.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from onshape_export.features import INCH  # noqa: E402
from onshape_export.sender import Tab, call, place_parts, send_features  # noqa: E402
from web.services.errors import ServiceError  # noqa: E402


def save(path, name, features, volume=None):
    """Write a part for this script to send."""
    with open(path, 'w') as f:
        json.dump({'name': name, 'expected_volume_in3': volume, 'features': features}, f, indent=1)


def main():
    parser = argparse.ArgumentParser(description='Send a part or placed parts to Onshape.')
    parser.add_argument('file')
    parser.add_argument('--to', required=True, help='URL of the Part Studio or Assembly tab')
    parser.add_argument('--check', action='store_true', help='compare the total volume of the tab')
    args = parser.parse_args()
    definition = json.loads(Path(args.file).read_text())
    try:
        tab = Tab.from_url(args.to)
        if 'transformGroups' in definition:
            place_parts(tab, definition['transformGroups'])
            return
        send_features(tab, definition['features'])
        if args.check:
            bodies = call('GET', f'/partstudios{tab.path}/massproperties')['bodies'].values()
            volume = sum(body['volume'][0] for body in bodies) / INCH ** 3
            print(f'volume {volume:.5f} in^3, expected {definition.get("expected_volume_in3")}')
    except ServiceError as error:
        sys.exit(error.message)


if __name__ == '__main__':
    main()
