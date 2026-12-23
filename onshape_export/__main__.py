"""Check a part, and send it to a new tab of an Onshape document.

    python -m onshape_export part.json
    python -m onshape_export part.json --to "<link to the document>"

The file holds what three of GPRO's ops return: {"part": get_part,
"material": get_material, "tools": list_tools}. Without --to nothing is sent.
"""
import argparse
import json
import sys
from pathlib import Path

from onshape_export import export_part
from onshape_export.sender import Tab, create_tab, send_features
from web.services.errors import ServiceError


def main():
    parser = argparse.ArgumentParser(prog='onshape_export', description='Send a GPRO part to Onshape.')
    parser.add_argument('file')
    parser.add_argument('--to', help='Link to the Onshape document to add it to')
    args = parser.parse_args()

    data = json.loads(Path(args.file).read_text())
    problems, features = export_part(data['part'], data['material'], data['tools'])
    for problem in problems:
        print(f'{problem.severity.upper()}: {problem.message}')
    if features is None:
        sys.exit("Not sent. This part can't go to Onshape yet.")
    print(f'{len(features)} features: ' + ', '.join(f['feature']['name'] for f in features))
    if args.to:
        try:
            tab = create_tab(Tab.from_url(args.to), data['part']['name'])
            print(tab.url)
            send_features(tab, features)
            print('Sent. GPRO has not recorded a link: use the upload_part_to_onshape op for that')
        except ServiceError as error:
            sys.exit(error.message)


if __name__ == '__main__':
    main()
