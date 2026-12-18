#!/usr/bin/env python3
"""Weekly vision-pack top-up (Dan, Dec 18 2026). Deterministic, $0, no agent.

For each of the 6 TCG genres: diff the hosted card DB (db/cards-<genre>.json;
Pokemon via TCGdex card list) against the vision pack index, embed missing
cards with the pack's own DINOv2 model (whole + art-region, f16), append,
bump version, update hashes/bytes. Publish happens in the workflow by
committing only the changed pack files; no new cards = no changes = no commit.

MTG: categories excluded from the original pack stay excluded via
mtg-excluded-baseline.json (ids missing at pipeline creation). Only ids
appearing after that baseline are added.
Digimon: art host 403s some clients; fetch retries with browser headers.
Fetch failures are reported and fail the run loudly (exit 1) AFTER other
genres complete, so one blocked host never silently stalls the rest.
"""
import argparse, hashlib, io, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor
import urllib.request

GENRES = {  # genre: (pack dir, db file or None)
    'pokemon': ('vision', None),
    'yugioh': ('vision-yugioh', 'db/cards-yugioh.json'),
    'mtg': ('vision-mtg', 'db/cards-mtg.json'),
    'onepiece': ('vision-onepiece', 'db/cards-onepiece.json'),
    'lorcana': ('vision-lorcana', 'db/cards-lorcana.json'),
    'digimon': ('vision-digimon', 'db/cards-digimon.json'),
}
MAX_ADD = 2000  # per genre per run; bounds Actions time, rest next week
ART = (0.055, 0.105, 0.945, 0.525)
UA = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36'

def fetch_bytes(url, tries=3):
    for a in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'image/avif,image/webp,image/*,*/*'})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            if len(data) > 1000:
                return data
        except Exception:
            time.sleep(1 + a)
    return None

def candidates(root, genre):
    """[(pack_id, img_url)] from the genre DB, deduped the way packs key ids."""
    _, dbfile = GENRES[genre]
    out, seen = [], set()
    if genre == 'pokemon':
        import subprocess as _sp
        rows = None
        for a in range(4):
            try:
                out = _sp.run(['curl','-sL','--max-time','60','-A',UA,'https://api.tcgdex.net/v2/en/cards'],capture_output=True,timeout=70).stdout
                rows = json.loads(out); break
            except Exception:
                time.sleep(2 + a * 3)
        if rows is None: raise RuntimeError('TCGdex card list fetch failed')
        for r in rows:
            if r.get('image') and r['id'] not in seen:
                seen.add(r['id']); out.append((r['id'], r['image'] + '/high.png'))
        return out
    rows = json.load(open(os.path.join(root, dbfile)))['rows']
    for r in rows:
        if not r.get('img'):
            continue
        pid = f"ygo:{r['pc']}" if genre == 'yugioh' and r.get('pc') else r['id']
        if pid not in seen:
            seen.add(pid); out.append((pid, r['img']))
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--genres', default=','.join(GENRES))
    args = ap.parse_args()
    root = args.root
    sess = None
    failures = []
    for genre in args.genres.split(','):
        packdir, _ = GENRES[genre]
        pdir = os.path.join(root, packdir)
        man = json.load(open(os.path.join(pdir, 'vision-manifest.json')))
        idx = json.load(open(os.path.join(pdir, man['indexFile'])))
        have = set(idx['ids'])
        excluded = set()
        if genre == 'mtg':
            excluded = set(json.load(open(os.path.join(root, 'tools/vision-packs/mtg-excluded-baseline.json'))))
        missing = [(i, u) for i, u in candidates(root, genre) if i not in have and i not in excluded]
        print(f"{genre}: pack v{man['version']} {len(have)} refs, {len(missing)} missing", flush=True)
        if args.dry_run or not missing:
            continue
        missing = missing[:MAX_ADD]
        if sess is None:
            import numpy as np, onnxruntime as ort
            sess = ort.InferenceSession(os.path.join(root, 'vision', man['modelFile']), providers=['CPUExecutionProvider'])
        import numpy as np
        from PIL import Image
        try:
            import pillow_avif  # noqa
        except Exception:
            pass
        MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        inp = sess.get_inputs()[0].name
        def embed(img):
            vecs = []
            for region in (None, ART):
                im = img
                if region:
                    w, h = im.size
                    im = im.crop((round(region[0]*w), round(region[1]*h), round(region[2]*w), round(region[3]*h)))
                w, h = im.size
                s = 256 / min(w, h)
                im = im.resize((round(w*s), round(h*s)), Image.BILINEAR)
                nw, nh = im.size
                im = im.crop(((nw-224)//2, (nh-224)//2, (nw-224)//2+224, (nh-224)//2+224))
                a = (np.asarray(im, dtype=np.float32) / 255.0 - MEAN) / STD
                y = sess.run(None, {inp: a.transpose(2, 0, 1)[None]})[0][0, 0].astype(np.float32)
                vecs.append(y / np.linalg.norm(y))
            return vecs
        with ThreadPoolExecutor(12) as ex:
            blobs = list(ex.map(lambda m: fetch_bytes(m[1]), missing))
        wb = bytearray(open(os.path.join(pdir, man['wholeFile']), 'rb').read())
        ab = bytearray(open(os.path.join(pdir, man['artFile']), 'rb').read())
        assert len(wb) == len(ab) == len(idx['ids']) * 384 * 2, (genre, len(wb), len(idx['ids']))
        added = 0
        for (pid, _), blob in zip(missing, blobs):
            if blob is None:
                failures.append(f"{genre}:{pid}"); continue
            try:
                img = Image.open(io.BytesIO(blob)).convert('RGB')
                w, a = embed(img)
            except Exception:
                failures.append(f"{genre}:{pid}"); continue
            wb += w.astype(np.float16).tobytes(); ab += a.astype(np.float16).tobytes()
            idx['ids'].append(pid); added += 1
        print(f"{genre}: added {added}, failed {len([f for f in failures if f.startswith(genre)])}", flush=True)
        if not added:
            continue
        open(os.path.join(pdir, man['wholeFile']), 'wb').write(wb)
        open(os.path.join(pdir, man['artFile']), 'wb').write(ab)
        idx_bytes = json.dumps(idx).encode()
        open(os.path.join(pdir, man['indexFile']), 'wb').write(idx_bytes)
        man['count'] = len(idx['ids']); man['version'] = int(man['version']) + 1
        man['bytes'] = len(wb) + len(ab) + len(idx_bytes)
        if 'hashes' in man:
            man['hashes']['whole'] = hashlib.sha256(wb).hexdigest()
            man['hashes']['art'] = hashlib.sha256(ab).hexdigest()
            man['hashes']['index'] = hashlib.sha256(idx_bytes).hexdigest()
        json.dump(man, open(os.path.join(pdir, 'vision-manifest.json'), 'w'), indent=2)
        print(f"{genre}: now v{man['version']} {man['count']} refs", flush=True)
    if failures:
        print(f"FETCH FAILURES ({len(failures)}): {failures[:20]}", flush=True)
        # Loud, but only if a whole genre is blocked or failures are heavy;
        # a handful of dead art URLs must not red-flag every week forever.
        by_genre = {}
        for f in failures:
            by_genre[f.split(':')[0]] = by_genre.get(f.split(':')[0], 0) + 1
        if any(v >= 25 for v in by_genre.values()):
            print(f"FAIL: heavy fetch failure {by_genre}", flush=True)
            return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
