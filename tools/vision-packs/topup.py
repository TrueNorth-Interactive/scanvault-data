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
Fetch (Dec 21 2026 fix, after 96 failures): urllib truncates through this
VM's egress proxy (IncompleteRead on ygoprodeck/wikimon), so curl is the
primary transport and urllib the fallback. Alternate art sources per genre:
Pokemon TCGdex 404 -> pokemontcg.io hires; Yu-Gi-Oh full -> cards_small;
Digimon host 403 -> Wikimon Dcg-<code>.jpg. A card no source has art for
(404 / Wikimon-missing: unreleased sets, 30th B/G/R) is a SOFT failure --
reported, retried next week, never heavy-fails the run. Hard failures
(403/timeout/truncate on every source) >=25 in a genre fail loudly AFTER
other genres complete, so one blocked host never stalls the rest.
"""
import argparse, hashlib, io, json, os, subprocess, sys, time, urllib.parse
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

def _is_image(data):
    return bool(data) and len(data) > 1000 and (
        data[:3] == b'\xff\xd8\xff' or data[:8] == b'\x89PNG\r\n\x1a\n'
        or data[:4] == b'RIFF' or data[:6] in (b'GIF87a', b'GIF89a')
        or data[4:12] in (b'ftypavif', b'ftypavis'))

def _curl(url):
    """(data, http_code). curl survives the egress proxy; urllib truncates."""
    try:
        r = subprocess.run(['curl', '-sL', '--max-time', '45', '-A', UA,
                            '-w', '\n%{http_code}', url],
                           capture_output=True, timeout=55)
        body, _, code = r.stdout.rpartition(b'\n')
        return body, int(code or 0)
    except Exception:
        return b'', 0

def _urllib(url):
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'image/avif,image/webp,image/*,*/*'})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read(), r.status
    except urllib.error.HTTPError as e:
        return b'', e.code
    except Exception:
        return b'', 0

def _wikimon_url(code):
    """Alternate Digimon art: Wikimon File:Dcg-<code>.jpg, or None."""
    api = ('https://wikimon.net/api.php?action=query&prop=imageinfo'
           '&iiprop=url&format=json&titles=' +
           urllib.parse.quote('File:Dcg-' + code + '.jpg'))
    body, code_http = _curl(api)
    if code_http != 200:
        return None
    try:
        for page in json.loads(body)['query']['pages'].values():
            if 'imageinfo' in page:
                return page['imageinfo'][0]['url']
    except Exception:
        pass
    return None

def alternate_urls(genre, pid, url):
    out = []
    if genre == 'pokemon':
        if url.endswith('/high.png'):
            out.append(url[:-len('/high.png')] + '/low.png')
        if '-' in pid:  # dc1-1 -> images.pokemontcg.io/dc1/1_hires.png
            set_id, local = pid.rsplit('-', 1)
            out.append(f'https://images.pokemontcg.io/{set_id}/{local}_hires.png')
            out.append(f'https://images.pokemontcg.io/{set_id}/{local}.png')
    elif genre == 'yugioh' and '/images/cards/' in url:
        out.append(url.replace('/images/cards/', '/images/cards_small/'))
    elif genre == 'digimon':
        w = _wikimon_url(pid.split(':', 1)[-1])
        if w:
            out.append(w)
    return out

def fetch_bytes(genre, pid, url):
    """(data|None, soft_no_art). Soft = every source confirms no art yet."""
    urls = [url] + alternate_urls(genre, pid, url)
    saw_404 = saw_hard = False
    for u in urls:
        for transport in (_curl, _urllib):
            data, code = transport(u)
            if code == 200 and _is_image(data):
                return data, False
            if code == 404 or data[:4] == b'<svg' or data[:5] == b'<?xml':
                saw_404 = True  # 404 or placeholder SVG = no art published
                break  # other transport will agree; try next URL
            saw_hard = True
        time.sleep(0.3)
    # Digimon primary 403s everyone; Wikimon-missing is the no-art signal.
    soft = saw_404 or (genre == 'digimon' and len(urls) == 1)
    return None, soft and not (saw_hard and genre != 'digimon' and not saw_404)

def candidates(root, genre):
    """[(pack_id, img_url)] from the genre DB, deduped the way packs key ids."""
    _, dbfile = GENRES[genre]
    out, seen = [], set()
    if genre == 'pokemon':
        import subprocess as _sp
        rows = None
        for a in range(4):
            try:
                raw = _sp.run(['curl','-sL','--max-time','60','-A',UA,'https://api.tcgdex.net/v2/en/cards'],capture_output=True,timeout=70).stdout
                rows = json.loads(raw); break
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
        with ThreadPoolExecutor(6) as ex:
            blobs = list(ex.map(lambda m: fetch_bytes(genre, m[0], m[1]), missing))
        wb = bytearray(open(os.path.join(pdir, man['wholeFile']), 'rb').read())
        ab = bytearray(open(os.path.join(pdir, man['artFile']), 'rb').read())
        assert len(wb) == len(ab) == len(idx['ids']) * 384 * 2, (genre, len(wb), len(idx['ids']))
        added = 0
        for (pid, _), (blob, soft) in zip(missing, blobs):
            if blob is None:
                failures.append((genre, pid, soft)); continue
            try:
                img = Image.open(io.BytesIO(blob)).convert('RGB')
                w, a = embed(img)
            except Exception:
                failures.append((genre, pid, False)); continue
            wb += w.astype(np.float16).tobytes(); ab += a.astype(np.float16).tobytes()
            idx['ids'].append(pid); added += 1
        gf = [f for f in failures if f[0] == genre]
        print(f"{genre}: added {added}, failed {len(gf)} "
              f"({sum(1 for f in gf if f[2])} no-art-yet, {sum(1 for f in gf if not f[2])} hard)", flush=True)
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
        soft = [f for f in failures if f[2]]
        hard = [f for f in failures if not f[2]]
        print(f"NO-ART-YET ({len(soft)}): {[f'{g}:{p}' for g, p, _ in soft[:20]]}", flush=True)
        print(f"HARD FETCH FAILURES ({len(hard)}): {[f'{g}:{p}' for g, p, _ in hard[:20]]}", flush=True)
        by_genre = {}
        for g, _, _ in hard:
            by_genre[g] = by_genre.get(g, 0) + 1
        if any(v >= 25 for v in by_genre.values()):
            print(f"FAIL: heavy hard fetch failure {by_genre}", flush=True)
            return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
