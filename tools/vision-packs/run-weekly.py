#!/usr/bin/env python3
"""VM runner: fetch pack+DB files, top up, publish changed files.

Used by the weekly cron until the workflow file can land in .github/workflows
(gh token lacks workflow scope). Exact filenames only; no change = no publish.

Publish transport (Dec 21 2026 fix): MTG whole/art are ~92 MB each. The
GitHub Contents API rejects them (HTTP 422, practical limit ~50 MB; the
blob API caps near 42 MB files), and splitting/gzipping the .f16 would
break the shipped app, which reads one exact-size raw file per manifest.
So publish is a real git push: shallow blobless fetch, read-tree, stage
only the changed pack files (+ these two pipeline files when they differ)
via hash-object/update-index --cacheinfo -- no checkout of the old large
blobs (write-tree --missing-ok: the blobless index names blobs we never
downloaded). Push runs pack.window=0: delta-diffing 92 MB embedding
blobs on this VM takes longer than uploading them whole. One commit for all changed
genres, so a failure can never strand one genre behind another (the
Dec 21 run lost One Piece behind MTG's 422). Live-verify after push:
raw manifest version/count plus sha256 of every changed file vs manifest.
"""
import hashlib, json, os, shutil, subprocess, sys, urllib.request

RAW = 'https://raw.githubusercontent.com/TrueNorth-Interactive/scanvault-data/main/'
REPO = 'https://github.com/TrueNorth-Interactive/scanvault-data.git'
PACKS = {'pokemon': 'vision', 'yugioh': 'vision-yugioh', 'mtg': 'vision-mtg',
         'onepiece': 'vision-onepiece', 'lorcana': 'vision-lorcana',
         'digimon': 'vision-digimon'}
WORK = os.path.expanduser('~/workspace/.bldtmp/pack-weekly')
SELF = os.path.dirname(os.path.abspath(__file__))


def get(path, dest):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    # curl first: urllib truncates large bodies through the egress proxy.
    r = subprocess.run(['curl', '-sfL', '--max-time', '300', RAW + path, '-o', dest])
    if r.returncode != 0 or not os.path.getsize(dest):
        urllib.request.urlretrieve(RAW + path, dest)


def git(repo, *args):
    r = subprocess.run(['git', '-C', repo, *args], capture_output=True,
                       text=True, env=dict(os.environ, GIT_TERMINAL_PROMPT='0'))
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr[-500:]}")
    return r.stdout.strip()


def publish(changed, old_dir):
    """changed: [(genre, dir, manifest)]. Returns commit sha or None."""
    # Pipeline self-update: ship topup.py/run-weekly.py when the copies
    # this run executed differ from what is live, so fixes persist.
    tool_files = []
    for name in ('topup.py', 'run-weekly.py'):
        local = os.path.join(SELF, name)
        if not os.path.exists(local):
            continue
        live = os.path.join(WORK, 'tools-live', name)
        get('tools/vision-packs/' + name, live)
        if open(local, 'rb').read() != open(live, 'rb').read():
            tool_files.append(('tools/vision-packs/' + name, local))
    if not changed and not tool_files:
        return None
    repo = os.path.join(WORK, 'repo-publish')
    if os.path.exists(repo):
        shutil.rmtree(repo)
    os.makedirs(repo)
    git(repo, 'init', '-q')
    git(repo, 'remote', 'add', 'origin', REPO)
    git(repo, 'fetch', '-q', '--depth', '1', '--filter=blob:none', 'origin', 'main')
    git(repo, 'read-tree', 'FETCH_HEAD')
    staged = []
    for genre, d, man in changed:
        for f in (man['wholeFile'], man['artFile'], man['indexFile'],
                  'vision-manifest.json'):
            staged.append((f'{d}/{f}', os.path.join(WORK, d, f)))
    staged += tool_files
    for path, local in staged:
        with open(local, 'rb') as fh:
            blob = subprocess.run(['git', '-C', repo, 'hash-object', '-w', '--stdin'],
                                  stdin=fh, capture_output=True, text=True,
                                  check=True).stdout.strip()
        git(repo, 'update-index', '--add', '--cacheinfo', f'100644,{blob},{path}')
        print('stage', path, os.path.getsize(local), flush=True)
    tree = git(repo, 'write-tree', '--missing-ok')
    if tree == git(repo, 'rev-parse', 'FETCH_HEAD^{tree}'):
        print('Publish tree identical to live -- nothing to push.', flush=True)
        return None
    parts = [f"{g} v{m['version']} ({m['count']} refs)" for g, _, m in changed]
    if tool_files:
        parts.append('pipeline fetch/publish fix')
    env = dict(os.environ, GIT_AUTHOR_NAME='True North Interactive',
               GIT_AUTHOR_EMAIL='truenorth.interactive1@gmail.com',
               GIT_COMMITTER_NAME='True North Interactive',
               GIT_COMMITTER_EMAIL='truenorth.interactive1@gmail.com',
               GIT_TERMINAL_PROMPT='0')
    commit = subprocess.run(['git', '-C', repo, 'commit-tree', tree, '-p',
                             'FETCH_HEAD', '-m',
                             'Vision pack top-up: ' + '; '.join(parts)],
                            capture_output=True, text=True, env=env,
                            check=True).stdout.strip()
    r = subprocess.run(['git', '-C', repo, '-c', 'pack.window=0',
                        '-c', 'core.compression=1', 'push', 'origin',
                        f'{commit}:main'],
                       capture_output=True, text=True, env=env)
    print(r.stderr[-1000:], flush=True)
    if r.returncode != 0:
        raise RuntimeError('git push failed')
    return commit


def live_verify(changed):
    for genre, d, man in changed:
        live = json.loads(subprocess.run(
            ['curl', '-sfL', '--max-time', '60', RAW + d + '/vision-manifest.json'],
            capture_output=True, check=True).stdout)
        assert live['version'] == man['version'] and live['count'] == man['count'], \
            (genre, live, man)
        for key, f in (('whole', man['wholeFile']), ('art', man['artFile']),
                       ('index', man['indexFile'])):
            h = hashlib.sha256()
            p = subprocess.Popen(['curl', '-sfL', '--max-time', '600', RAW + f'{d}/{f}'],
                                 stdout=subprocess.PIPE)
            while True:
                chunk = p.stdout.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
            assert p.wait() == 0, (genre, f, 'download failed')
            assert h.hexdigest() == man['hashes'][key], (genre, f, 'hash mismatch')
            print(genre, f, 'live sha256 OK', flush=True)
        print(genre, 'live verified v', man['version'], man['count'], flush=True)


def main():
    if os.path.exists(WORK):
        shutil.rmtree(WORK)
    os.makedirs(WORK + '/tools/vision-packs')
    # Prefer the pipeline copies beside this script (self-update path);
    # fall back to live copies on a bare cron download of run-weekly.py.
    for name in ('topup.py', 'mtg-excluded-baseline.json'):
        local = os.path.join(SELF, name)
        dest = WORK + '/tools/vision-packs/' + name
        if os.path.exists(local) and os.path.abspath(local) != os.path.abspath(dest):
            shutil.copy(local, dest)
        else:
            get('tools/vision-packs/' + name, dest)
    get('vision/dinov2-small-quantized.onnx', WORK + '/vision/dinov2-small-quantized.onnx')
    before, old_dir = {}, os.path.join(WORK, 'old')
    for genre, d in PACKS.items():
        get(f'{d}/vision-manifest.json', f'{WORK}/{d}/vision-manifest.json')
        man = json.load(open(f'{WORK}/{d}/vision-manifest.json'))
        before[genre] = man['version']
        for f in (man['indexFile'], man['wholeFile'], man['artFile']):
            get(f'{d}/{f}', f'{WORK}/{d}/{f}')
            if f != man['indexFile']:
                os.makedirs(os.path.join(old_dir, d), exist_ok=True)
                shutil.copy(f'{WORK}/{d}/{f}', os.path.join(old_dir, d, f))
        if genre != 'pokemon':
            get(f'db/cards-{genre}.json', f'{WORK}/db/cards-{genre}.json')
    env = dict(os.environ, PYTHONPATH=os.path.expanduser('~/.local/lib/python3.12/site-packages'))
    r = subprocess.run([sys.executable, WORK + '/tools/vision-packs/topup.py',
                        '--root', WORK], env=env)
    changed = []
    for genre, d in PACKS.items():
        man = json.load(open(f'{WORK}/{d}/vision-manifest.json'))
        if man['version'] != before[genre]:
            changed.append((genre, d, man))
    commit = publish(changed, old_dir)
    if commit:
        print('published commit', commit, flush=True)
        live_verify(changed)
    elif not changed:
        print('No new cards — nothing published.')
    return r.returncode


if __name__ == '__main__':
    sys.exit(main())
