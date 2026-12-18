#!/usr/bin/env python3
"""VM runner: fetch pack+DB files, top up, publish changed files via API.
Used by the weekly cron until the workflow file can land in .github/workflows
(gh token lacks workflow scope). Exact filenames only; no change = no publish."""
import base64, json, os, shutil, subprocess, sys, urllib.request
RAW = 'https://raw.githubusercontent.com/TrueNorth-Interactive/scanvault-data/main/'
PACKS = {'pokemon':'vision','yugioh':'vision-yugioh','mtg':'vision-mtg','onepiece':'vision-onepiece','lorcana':'vision-lorcana','digimon':'vision-digimon'}
WORK = os.path.expanduser('~/workspace/.bldtmp/pack-weekly')
def get(path, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    urllib.request.urlretrieve(RAW + path, dest)
def main():
    if os.path.exists(WORK): shutil.rmtree(WORK)
    os.makedirs(WORK + '/tools/vision-packs')
    get('tools/vision-packs/topup.py', WORK + '/tools/vision-packs/topup.py')
    get('tools/vision-packs/mtg-excluded-baseline.json', WORK + '/tools/vision-packs/mtg-excluded-baseline.json')
    get('vision/dinov2-small-quantized.onnx', WORK + '/vision/dinov2-small-quantized.onnx')
    before = {}
    for genre, d in PACKS.items():
        get(f'{d}/vision-manifest.json', f'{WORK}/{d}/vision-manifest.json')
        man = json.load(open(f'{WORK}/{d}/vision-manifest.json'))
        before[genre] = man['version']
        for f in (man['indexFile'], man['wholeFile'], man['artFile']):
            get(f'{d}/{f}', f'{WORK}/{d}/{f}')
        if genre != 'pokemon':
            get(f'db/cards-{genre}.json', f'{WORK}/db/cards-{genre}.json')
    env = dict(os.environ, PYTHONPATH=os.path.expanduser('~/.local/lib/python3.12/site-packages'))
    r = subprocess.run([sys.executable, WORK + '/tools/vision-packs/topup.py', '--root', WORK], env=env)
    changed = []
    for genre, d in PACKS.items():
        man = json.load(open(f'{WORK}/{d}/vision-manifest.json'))
        if man['version'] != before[genre]:
            changed.append((genre, d, man))
    for genre, d, man in changed:
        for f in (man['wholeFile'], man['artFile'], man['indexFile'], 'vision-manifest.json'):
            path = f'{d}/{f}'
            cur = json.loads(subprocess.run(['gh','api',f'repos/TrueNorth-Interactive/scanvault-data/contents/{path}'],capture_output=True,text=True).stdout)
            payload = json.dumps({'message': f"Vision pack top-up: {genre} v{man['version']} ({man['count']} refs)",
                'content': base64.b64encode(open(f'{WORK}/{d}/{f}','rb').read()).decode(), 'sha': cur['sha']})
            p = subprocess.run(['gh','api','-X','PUT',f'repos/TrueNorth-Interactive/scanvault-data/contents/{path}','--input','-'],input=payload,capture_output=True,text=True)
            print(path, 'OK' if p.returncode == 0 else 'FAIL ' + p.stderr[:200], flush=True)
            if p.returncode != 0: return 1
        # live verify manifest
        live = json.load(urllib.request.urlopen(RAW + d + '/vision-manifest.json'))
        assert live['version'] == man['version'] and live['count'] == man['count'], (genre, live)
        print(genre, 'live verified v', man['version'], man['count'], flush=True)
    if not changed: print('No new cards — nothing published.')
    return r.returncode
if __name__ == '__main__':
    sys.exit(main())
