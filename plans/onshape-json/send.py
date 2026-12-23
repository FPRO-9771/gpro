"""Sends to Onshape: a part's features, or parts placed in an assembly. See README.md.

    python send.py part.json --to "<Part Studio URL>"        one API call a feature
    python send.py placed.json --to "<Assembly URL>"         one API call
    ... --check                                              compare the volume (1 more call)

The key comes from ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY, in the environment
or the project's .env. Calls are logged with GPRO's own, in output/onshape/calls.log.
"""
import argparse
import json
import os
import re
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
API = 'https://cad.onshape.com/api/v10'
TAB_URL = re.compile(r'^https://cad\.onshape\.com/documents/(\w+)/w/(\w+)/e/(\w+)')
calls = 0


def call(method, path, body=None):
    global calls
    calls += 1
    keys = os.environ.get('ONSHAPE_ACCESS_KEY'), os.environ.get('ONSHAPE_SECRET_KEY')
    if not all(keys):
        raise SystemExit('ONSHAPE_ACCESS_KEY and ONSHAPE_SECRET_KEY are not set')
    response = requests.request(method, API + path, json=body, auth=keys, timeout=60,
                                headers={'Accept': 'application/json'})
    log = ROOT / 'output' / 'onshape' / 'calls.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, 'a') as f:
        f.write(f'{time.strftime("%Y-%m-%d %H:%M:%S")} {response.status_code} {method} {API}{path}\n')
    if not response.ok:
        raise SystemExit(f'{method} {path}: HTTP {response.status_code}\n{response.text[:3000]}')
    return response.json()


def send_features(definition, studio):
    ids = {}
    for body in definition['features']:
        text = json.dumps(body)
        for name, feature_id in ids.items():
            text = text.replace('{{' + name + '}}', feature_id)
        if '{{' in text:
            raise SystemExit('A {{name}} does not match the name of an earlier feature')
        result = call('POST', studio + '/features', json.loads(text))
        name, status = body['feature']['name'], result['featureState']['featureStatus']
        ids[name] = result['feature']['featureId']
        print(f'{name}: {status}')
        if status != 'OK':
            raise SystemExit(json.dumps(result['featureState'], indent=2))


def main():
    parser = argparse.ArgumentParser(description='Send a part or placed parts to Onshape.')
    parser.add_argument('file')
    parser.add_argument('--to', required=True, help='URL of the Part Studio or Assembly tab')
    parser.add_argument('--check', action='store_true', help='compare the total volume of the tab')
    args = parser.parse_args()
    load_dotenv(ROOT / '.env')
    definition = json.loads(Path(args.file).read_text())
    match = TAB_URL.match(args.to)
    if not match:
        raise SystemExit('--to needs a tab URL: https://cad.onshape.com/documents/<id>/w/<id>/e/<id>')
    tab = '/d/{}/w/{}/e/{}'.format(*match.groups())

    if 'transformGroups' in definition:
        call('POST', f'/assemblies{tab}/transformedinstances', definition)
        print(f'{len(definition["transformGroups"])} placed')
    else:
        send_features(definition, '/partstudios' + tab)
        if args.check:
            bodies = call('GET', f'/partstudios{tab}/massproperties')['bodies'].values()
            volume = sum(body['volume'][0] for body in bodies) / 0.0254 ** 3
            print(f'volume {volume:.5f} in^3, expected {definition.get("expected_volume_in3")}')
    print(f'{calls} API calls')


if __name__ == '__main__':
    main()
