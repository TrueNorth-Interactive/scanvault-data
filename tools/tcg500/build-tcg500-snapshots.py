#!/usr/bin/env python3
"""Build the TCG 500 daily snapshot files for scanvault-data.

Daily job (early morning ET): pulls one tcgplayer market close per
constituent from pokemontcg.io, appends it to each card's rolling series,
steps the equal-weighted index, and writes tcg500-index.json +
tcg500-snapshots.json. These are the files the app's tcg500 remote-data
kind fetches on its daily check — no app build is needed to refresh them.

Methodology (v2 since Nov 8, 2026 — rail switch + rebase; v1 before that,
published in the app's methodology footnote):
  - Constituents: the Pokémon 100 — top 100 Pokemon cards by 90-day
    traded value, reconstituted monthly by a research pass (see
    tools/tcg500-constituents.json, produced by that pass — this script
    does NOT choose constituents). The 100-file contract (R34, Nov 2026):
    the file holds 100 entries, NOT 500; do not fake 500.
  - WAIT rule (R34, Nov 2026, parent decision 14): a constituent with no
    market price anywhere (e.g. the 49 recent Mega Evolution cards, which
    have no TCGplayer prices at all on pokemontcg.io) is EXCLUDED from the
    published snapshots, counted in the index's waitingCount, and joins
    automatically the day it first prices. It NEVER blocks publishing —
    the app validator rejects any card with empty closes, so an empty
    closes array must never be published. waitingCount is the honest
    record of how many constituents are still waiting.
  - Index: equal-weighted average of daily % moves, base 1000 at launch.
  - 7-day stale rule: a card whose latest close is more than 7 days older
    than the snapshot date is excluded from that day's move math, kept at
    its last close, and counted in staleCount for the app's footnote.

Price source (Nov 8, 2026 — methodology v2): TCGdex tcgplayer prices
(primary rail, --source tcgdex). Variant pick: normal market, else
holofoil, else reverse-holofoil, else 1stEditionHolofoil, else the first
variant carrying a marketPrice — the same order the app's TDX_FINISH /
TDX_TPKEY maps use. TCGdex card ids differ from pokemontcg.io ids
(e.g. sv8pt5-161 -> sv08.5-161); the builder resolves them from
tools/tcg500-tcgdex-ids.json (cached, verified against TCGdex set lists),
falling back to the constituents' image URLs, a deterministic set-part
converter, then TCGdex name search. Sale counts are NOT available on
this rail, so closes carry s=null (sales unknown) until the PriceCharting
sold-listings enrichment pass lands; the app renders "sales unknown"
rather than inventing a count. The PSA worker is slab estimates only and
does not feed this index. pokemontcg.io remains reachable behind
--source pokemontcg as the rollback rail (its TCGplayer mirror froze at
updatedAt 2026/10/15 on Oct 15, 2026 — see the freshness note below).

API key: optional. Read from --api-key or the POKEMONTCG_API_KEY
environment variable; NEVER baked into the script or the output files.
Verified limits (official docs, fetched Nov 2, 2026):
  - No key: 1,000 requests/day, max 30/minute — the 100 constituents fit
    the daily quota easily, so the script pulls BULK (one paginated set
    pull per set, pageSize 100, select=id,tcgplayer) and only falls back
    to singles for cards the set pulls miss. No rate-limit headers are
    sent, so the script paces itself: --delay defaults to 2.0s between
    requests (the keyless 30/min ceiling).
  - With key (default tier): 20,000/day. A dedicated job key also isolates
    the job from the app's live-scan traffic quota. Registration could not
    be verified as still open (unconfirmed third-party claims of a
    Mar 1, 2027 v2 end-of-life) — verify at dev.pokemontcg.io before
    building long-term on this API.
Freshness gate (Nov 8, 2026 — rail switch): pokemontcg.io's TCGplayer
mirror froze at updatedAt 2026/10/15 for 24 days (first flagged Nov 2)
and the API itself degraded (500/502 storm), so the primary rail moved
to TCGdex (FEED-FREEZE.md). The script prints the updated values it saw
(pricing.tcgplayer.updated per card); the daily run must flag a frozen
feed (values identical to the previous snapshot) in its timeline note,
and the index must not be presented as daily-moving until a multi-day
check shows the stamp advancing. Rebase (methodology v2, --rebase):
the rail switch restarts the index at 1000.0 with fresh history and
single-point closes — the gap between the frozen rail's values and the
new rail's values is a rail change, not a market move, and must never
publish as one. --rebase is a ONE-SHOT flag for the switch run only;
later runs step normally from the rebased base.

Snapshot date: --as-of, defaulting to TODAY in America/Toronto. The
prices pulled are the feed's current market prices (TCGdex stamps them
intraday), so the snapshot is dated the day it was pulled. The old
yesterday default, combined with the job actually running in the
evening ET, labelled fresh prices two days old (Dec 14, 2026: prices
pulled Dec 13 evening, feed dated Dec 13, snapshot stamped Dec 12).

This script NEVER writes sample:true — sample fixtures live only under
mm-shot/tcg500/ for the UI rig and are never published to scanvault-data.

Usage:
  python3 tools/build-tcg500-snapshots.py \
    --constituents tools/tcg500-constituents.json \
    --prev-dir ~/workspace/scanvault-data \
    --out-dir /tmp/tcg500-out
Rebase run (methodology v2, one-shot — the rail-switch run only):
  python3 tools/build-tcg500-snapshots.py \
    --constituents tools/tcg500-constituents.json \
    --prev-dir ~/workspace/scanvault-data \
    --out-dir /tmp/tcg500-out --source tcgdex --rebase --as-of 2026-11-07
Then copy the two outputs into ~/workspace/scanvault-data and publish
(targeted git add of exactly those two files, commit, push) per the
daily cron task file.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.pokemontcg.io/v2/cards/"
TCGDEX_BASE = "https://api.tcgdex.net/v2/en/cards/"
MAX_CLOSES = 31
VARIANT_ORDER = ["normal", "holofoil", "reverseHolofoil", "1stEdition"]
# TCGdex pricing.tcgplayer keys, in the same pick order the app's
# TDX_TPKEY map uses (js/api.js): normal -> holofoil -> reverse-holofoil
# -> 1stEditionHolofoil -> first variant with a marketPrice.
TCGDEX_TPKEYS = ["normal", "holofoil", "reverse-holofoil", "1stEditionHolofoil"]
# pokemontcg.io set part -> TCGdex set part, for set ids the regular
# converter cannot derive (30th Celebration, Black Bolt suffix, etc.).
# The committed tools/tcg500-tcgdex-ids.json cache covers every current
# constituent; this is only for future reconstitutions.
TDX_SET_SPECIALS = {"me55": "30th", "me55c": "30th-c", "zsv10pt5": "sv10.5b"}


def et_today():
    try:
        from zoneinfo import ZoneInfo
        now = datetime.datetime.now(ZoneInfo("America/Toronto"))
    except Exception as e:
        print("WARN: zoneinfo America/Toronto unavailable (%s); using UTC" % e, file=sys.stderr)
        now = datetime.datetime.now(datetime.timezone.utc)
    return now.date().isoformat()


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def pick_market(card):
    """Return the tcgplayer market price for one pokemontcg.io card, or None."""
    try:
        prices = card["tcgplayer"]["prices"]
    except (KeyError, TypeError):
        return None
    for variant in VARIANT_ORDER:
        entry = prices.get(variant)
        if entry and isinstance(entry.get("market"), (int, float)):
            return float(entry["market"])
    for entry in prices.values():
        if isinstance(entry, dict) and isinstance(entry.get("market"), (int, float)):
            return float(entry["market"])
    return None


def _http_json(url, api_key, timeout=30):
    """GET one URL with retries (500/502/429 + network errors, backoff).
    pokemontcg.io is flaky from this VM (frequent 500/502, never a 429 in
    probing) — a single attempt is not a result. Returns parsed JSON or None."""
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "ScanVault-TCG500-Snapshot/1.0")
    if api_key:
        req.add_header("X-Api-Key", api_key)
    delay = 1.0
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(delay)
                delay *= 2
                continue
            print("WARN: %s -> HTTP %s" % (url, e.code), file=sys.stderr)
            return None
        except Exception as e:
            if attempt < 4:
                time.sleep(delay)
                delay *= 2
                continue
            print("WARN: %s -> %s" % (url, e), file=sys.stderr)
            return None
    return None


def fetch_card(card_id, api_key, timeout=30):
    """Single-card fetch. Returns (market or None, tcgplayer updatedAt or None)."""
    payload = _http_json(API_BASE + card_id, api_key, timeout)
    if not payload:
        return None, None
    data = payload.get("data") or {}
    updated = None
    try:
        updated = (data.get("tcgplayer") or {}).get("updatedAt")
    except (AttributeError, TypeError):
        updated = None
    return pick_market(data), updated


def fetch_set_cards(set_id, api_key, pace):
    """Bulk fetch for one pokemontcg.io set: pageSize 100 pages (the 250
    page proved flaky for large sets in probing), select limited to the
    fields the job needs. Returns {cardId: (market, updatedAt)}."""
    out = {}
    page = 1
    while True:
        q = "set.id:%s" % set_id
        url = (API_BASE + "?q=" + urllib.parse.quote(q) +
               "&page=%d&pageSize=100&select=id,tcgplayer" % page)
        payload = _http_json(url, api_key)
        if not payload:
            break
        for data in payload.get("data") or []:
            if not data.get("id"):
                continue
            updated = None
            try:
                updated = (data.get("tcgplayer") or {}).get("updatedAt")
            except (AttributeError, TypeError):
                updated = None
            out[data["id"]] = (pick_market(data), updated)
        total = payload.get("totalCount") or 0
        count = payload.get("count") or 0
        if page * 100 >= total or count == 0:
            break
        page += 1
        if pace > 0:
            time.sleep(pace)
    return out


def pick_market_tcgdex(detail):
    """Return (tcgplayer market price, updated date YYYY-MM-DD) for one
    TCGdex full-card detail, or (None, None). Mirrors the app's
    tcgdexNormalize (js/api.js): variants_detailed[].pricing.tcgplayer,
    keys via TDX_TPKEY, updated = max pricing.tcgplayer.updated."""
    try:
        variants = detail.get("variants_detailed") or []
    except (AttributeError, TypeError):
        return None, None
    by_key = {}
    updated = ""
    # variants_detailed first, then top-level pricing: some cards
    # (Gardevoir ex sv01-245, Jessie & James sm115-68, the XY megas)
    # carry pricing only at the top level while their
    # variants_detailed entries have no pricing block -- reading
    # variants only made those cards look priceless (Dec 14, 2026).
    sources = []
    for v in variants:
        try:
            sources.append((v.get("pricing") or {}).get("tcgplayer") or {})
        except (AttributeError, TypeError):
            continue
    try:
        sources.append((detail.get("pricing") or {}).get("tcgplayer") or {})
    except (AttributeError, TypeError):
        pass
    for tp in sources:
        if not isinstance(tp, dict):
            continue
        if tp.get("updated") and tp["updated"] > updated:
            updated = tp["updated"]
        for key, sub in tp.items():
            if isinstance(sub, dict) and isinstance(sub.get("marketPrice"), (int, float)):
                if key not in by_key:
                    by_key[key] = float(sub["marketPrice"])
    upd = updated[:10] if updated else None
    for key in TCGDEX_TPKEYS:
        if key in by_key:
            return by_key[key], upd
    if by_key:
        return next(iter(by_key.values())), upd
    return None, upd


def _norm_name(s):
    """Normalize a card name for comparison: strip diacritics, lowercase,
    hyphens/underscores to spaces, collapse whitespace. TCGdex and
    pokemontcg.io spell the same card differently ('M Charizard EX' vs
    'M Charizard-EX', 'Poké Pad' vs 'Poke Pad') — an exact comparison
    would reject a correct mapping. Normalization only bridges spelling;
    the id still comes from the verified map, so a genuinely wrong card
    (a different name) still fails."""
    import unicodedata
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[-_]+", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def fetch_card_tcgdex(tdx_id, expect_name=None):
    """Single-card fetch from TCGdex. Returns (market or None, updated
    date YYYY-MM-DD or None). A name mismatch (wrong mapping) is treated
    as no price — never publish a price for the wrong card."""
    payload = _http_json(TCGDEX_BASE + urllib.parse.quote(tdx_id), None)
    if not payload:
        return None, None
    if expect_name and _norm_name(payload.get("name")) != _norm_name(expect_name):
        print("WARN: TCGdex %s returned name %r, expected %r — ignoring" %
              (tdx_id, payload.get("name"), expect_name), file=sys.stderr)
        return None, None
    return pick_market_tcgdex(payload)


def load_id_map(path):
    """Load the committed {pokemontcg.io id: TCGdex id} cache. Default:
    tcg500-tcgdex-ids.json next to this script. Missing/unreadable -> {}."""
    if path is None:
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "tcg500-tcgdex-ids.json")
    try:
        doc = load_json(path)
    except Exception:
        return {}
    if isinstance(doc, dict) and isinstance(doc.get("ids"), dict):
        return doc["ids"]
    if isinstance(doc, dict):
        return doc
    return {}


def tcgdex_id_for(con, id_map):
    """Resolve a constituent's TCGdex card id. Order: committed id-map
    cache, image-URL derivation (constituents' images are TCGdex asset
    URLs: assets.tcgdex.net/en/<series>/<set>/<local>), deterministic
    set-part converter, None (caller then tries name search). Never
    guess: the converter pads only sv/me-era numbers (sv8pt5 -> sv08.5,
    me5 -> me05); XY/EX-era ids (xy6, ex1) are left alone because
    TCGdex does not pad them."""
    cid = con.get("id")
    if not cid:
        return None
    if id_map and cid in id_map:
        return id_map[cid]
    img = con.get("image") or ""
    parts = img.split("/")
    if len(parts) >= 7 and parts[2] == "assets.tcgdex.net":
        return parts[5] + "-" + parts[6]
    if "-" in cid:
        set_part, local = cid.rsplit("-", 1)
        if set_part in TDX_SET_SPECIALS:
            return TDX_SET_SPECIALS[set_part] + "-" + local
        m = re.match(r"^(sv|me)(\d+)(pt5)?$", set_part)
        if m:
            num = m.group(2).zfill(2)
            suffix = ".5" if m.group(3) else ""
            return m.group(1) + num + suffix + "-" + local
    return None


def search_tcgdex_id(con, exclude_id=None):
    """Last-resort resolution: TCGdex name search. Returns the TCGdex id
    only on an unambiguous exact-name match (exactly one hit, or exactly
    one hit in the constituent's derived set); otherwise None."""
    name = con.get("name")
    if not name:
        return None
    payload = _http_json(TCGDEX_BASE + "?name=" + urllib.parse.quote(name), None)
    if not isinstance(payload, list):
        return None
    hits = [r for r in payload if isinstance(r, dict) and _norm_name(r.get("name")) == _norm_name(name)
            and r.get("id") != exclude_id]
    if len(hits) == 1:
        return hits[0]["id"]
    img = con.get("image") or ""
    parts = img.split("/")
    if len(parts) >= 7 and parts[2] == "assets.tcgdex.net":
        in_set = [r for r in hits
                  if isinstance(r.get("set"), dict) and r["set"].get("id") == parts[5]]
        if len(in_set) == 1:
            return in_set[0]["id"]
    return None


def next_method_version(prev_index, rebase):
    """Methodology version for this run: a rebase bumps the previous
    version by one (v1 -> v2 on the TCGdex switch; a future rollback
    rebase would go v2 -> v3); otherwise the previous version persists
    (first run: "1")."""
    try:
        prev = int((prev_index or {}).get("methodologyVersion") or 1)
    except (TypeError, ValueError):
        prev = 1
    return str(prev + 1) if rebase else str(prev)


def day_offset(date_str, days):
    d = datetime.date.fromisoformat(date_str) + datetime.timedelta(days=days)
    return d.isoformat()


def maybe_reconstitute(as_of, prev_index, constituents_path):
    """Monthly reconstitution, run from inside the daily job.

    The repo token cannot create/update workflow files (no workflow
    scope -- Dec 14, 2026 push rejected), so there is no separate
    monthly workflow. Instead, on GitHub Actions only, in the first
    10 days of a month whose list has not been rebuilt yet, the daily
    builder first runs reconstitute-monthly.py for the just-ended
    month and commits the new constituents itself (same self-commit
    pattern as hot-products-watch.py). Retrying across the window
    covers the TCGplayer post landing a few days into the month.
    Any failure reverts the constituents files and the daily snapshot
    publishes with the previous list -- never half-rebuilt.
    Returns (reconstituted_on, note) or (None, None)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return None, None
    try:
        d = datetime.date.fromisoformat(as_of)
    except ValueError:
        return None, None
    if d.day > 10 or d.weekday() >= 5:
        return None, None
    last = (prev_index or {}).get("reconstitutedOn") or ""
    if last[:7] >= as_of[:7]:
        return None, None
    script_dir = os.path.dirname(os.path.abspath(__file__))
    recon = os.path.join(script_dir, "reconstitute-monthly.py")
    if not os.path.exists(recon):
        return None, None
    prev_month = (d.replace(day=1) - datetime.timedelta(days=1)).strftime("%Y-%m")
    print("Monthly reconstitution due (last: %s); running for %s" % (last or "never", prev_month))
    repo = os.path.dirname(os.path.dirname(script_dir))
    files = [os.path.join("tools", "tcg500", "tcg500-constituents.json"),
             os.path.join("tools", "tcg500", "tcg500-tcgdex-ids.json"),
             os.path.join("tools", "tcg500", "reconstitution-%s.md" % prev_month)]
    def git(*a):
        return subprocess.run(["git", "-C", repo] + list(a),
                              capture_output=True, text=True, timeout=120)
    try:
        r = subprocess.run([sys.executable, recon, "--month", prev_month],
                           capture_output=True, text=True, timeout=1800)
        print(r.stdout[-4000:])
        if r.returncode != 0:
            print("WARN: reconstitution failed (%s); keeping previous list. %s"
                  % (r.returncode, r.stderr[-1000:]), file=sys.stderr)
            git("checkout", "--", *files[:2])
            return None, None
        git("add", *files)
        if git("diff", "--cached", "--quiet").returncode == 0:
            print("Reconstitution produced no changes.")
            return None, None
        c = git("commit", "-m", "Pokemon 100 reconstitution %s (monthly automation)" % prev_month)
        p = git("push", "origin", "main") if c.returncode == 0 else c
        if p.returncode != 0:
            print("WARN: reconstitution commit/push failed; reverting. %s"
                  % (p.stderr or p.stdout)[-1000:], file=sys.stderr)
            git("reset", "--hard", "HEAD~1") if c.returncode == 0 else git("checkout", "--", *files[:2])
            return None, None
    except Exception as e:
        print("WARN: reconstitution error %s; keeping previous list" % e, file=sys.stderr)
        try:
            git("checkout", "--", *files[:2])
        except Exception:
            pass
        return None, None
    note = ("Monthly rebuild from %s best-sellers: cards need real sales "
            "evidence and a usable price over $5 to count."
            % datetime.date(int(prev_month[:4]), int(prev_month[5:7]), 1).strftime("%B"))
    return as_of, note


def main():
    ap = argparse.ArgumentParser(description="Build TCG 500 daily snapshots")
    ap.add_argument("--constituents", required=True, help="JSON list of constituent cards")
    ap.add_argument("--prev-dir", default=None, help="Dir with previous tcg500-*.json (optional, first run)")
    ap.add_argument("--out-dir", required=True, help="Dir to write the two outputs")
    ap.add_argument("--api-key", default=os.environ.get("POKEMONTCG_API_KEY", ""))
    ap.add_argument("--as-of", default=None, help="Snapshot date YYYY-MM-DD (default: today ET)")
    ap.add_argument("--delay", type=float, default=None, help="Seconds between API calls (default: 1.0 on tcgdex, 2.0 on pokemontcg)")
    ap.add_argument("--source", choices=["tcgdex", "pokemontcg"], default="tcgdex",
                    help="Price rail (default: tcgdex; pokemontcg = rollback rail)")
    ap.add_argument("--rebase", action="store_true",
                    help="One-shot methodology-v2 rebase: index restarts at 1000.0, history restarts, closes reset to today only")
    ap.add_argument("--id-map", default=None,
                    help="JSON {pokemontcg.io id: TCGdex id} (default: tcg500-tcgdex-ids.json next to this script, if present)")
    args = ap.parse_args()

    as_of = args.as_of or et_today()
    try:
        datetime.date.fromisoformat(as_of)
    except ValueError:
        print("ERROR: --as-of must be YYYY-MM-DD", file=sys.stderr)
        return 2

    prev_index = None
    prev_snaps = None
    if args.prev_dir:
        try:
            prev_index = load_json(os.path.join(args.prev_dir, "tcg500-index.json"))
        except Exception:
            prev_index = None
        try:
            prev_snaps = load_json(os.path.join(args.prev_dir, "tcg500-snapshots.json"))
        except Exception:
            prev_snaps = None

    recon_on, recon_note = maybe_reconstitute(as_of, prev_index, args.constituents)

    try:
        constituents = load_json(args.constituents)
    except Exception as e:
        print("ERROR: cannot read constituents: %s" % e, file=sys.stderr)
        return 2
    if not isinstance(constituents, list) or not constituents:
        print("ERROR: constituents file must be a non-empty list", file=sys.stderr)
        return 2
    prev_cards = {}
    if prev_snaps and isinstance(prev_snaps.get("cards"), list):
        for c in prev_snaps["cards"]:
            if isinstance(c, dict) and c.get("id"):
                prev_cards[c["id"]] = c

    out_cards = []
    gap_pool_ids = set()
    refreshed = 0
    failed = 0
    updated_seen = set()
    delay = args.delay if args.delay is not None else (1.0 if args.source == "tcgdex" else 2.0)
    # TCGdex rail: resolve ids once, then single-card fetches (the TCGdex
    # set endpoint embeds summary cards only — no pricing — so bulk does
    # not transfer). pokemontcg rail: bulk per-set pulls + singles fallback.
    id_map = load_id_map(args.id_map) if args.source == "tcgdex" else {}
    bulk = {}
    if args.source == "pokemontcg":
        # Bulk first: one paginated pull per set covers most constituents in a
        # handful of calls (vs 100 singles). Cards the set pulls miss (setId
        # mismatch, unlisted printing) fall back to single-card fetches below.
        # setId should be the pokemontcg.io set id; a TCGdex-only id simply
        # yields no bulk rows and falls back, slower but correct.
        set_ids = sorted({c.get("setId") for c in constituents if c.get("setId")})
        for sid in set_ids:
            rows = fetch_set_cards(sid, args.api_key, delay)
            bulk.update(rows)
            if delay > 0:
                time.sleep(delay)
    for con in constituents:
        cid = con.get("id")
        if not cid:
            continue
        # No-sales-evidence gap-pool rows are research placeholders, not
        # index constituents. They stay waiting until real traded-value
        # evidence replaces the placeholder note; pricing them anyway let
        # thin/no-sales cards skew the index and movers (Dec 6, 2026).
        if str(con.get("why") or "").strip().upper().startswith("GAP POOL ONLY"):
            gap_pool_ids.add(cid)
            out_cards.append({"id": cid, "name": con.get("name", ""), "closes": []})
            continue
        card = {
            "id": cid,
            "name": con.get("name", ""),
            "number": con.get("number", ""),
            "set": con.get("set", ""),
            "setId": con.get("setId", ""),
            "rarity": con.get("rarity"),
            "image": con.get("image"),
            # Rebase: closes restart from today only — yesterday's closes
            # are the OLD rail's values and must never feed move math.
            # Identity correction (image/mapping changed): old closes belong
            # to the wrong card and must not carry into move math.
            "closes": ([] if args.rebase or any((prev_cards.get(cid) or {}).get(k) and con.get(k) and (prev_cards.get(cid) or {}).get(k) != con.get(k) for k in ("image", "setId", "number", "tcgdexId")) else
                       list((prev_cards.get(cid) or {}).get("closes") or [])),
        }
        # Drop a duplicate close for as_of (idempotent re-run), then append.
        card["closes"] = [cl for cl in card["closes"] if cl.get("d") != as_of]
        if args.source == "tcgdex":
            market, updated = None, None
            tdx_id = tcgdex_id_for(con, id_map)
            if tdx_id:
                market, updated = fetch_card_tcgdex(tdx_id, con.get("name", ""))
            if market is None:
                # 404 / wrong card / no price on the derived id: re-resolve
                # once via name search; never publish a guessed price.
                alt = search_tcgdex_id(con, exclude_id=tdx_id)
                if alt:
                    market, updated = fetch_card_tcgdex(alt, con.get("name", ""))
            if delay > 0:
                time.sleep(delay)
        else:
            market, updated = bulk.get(cid, (None, None))
            if market is None:
                market, updated = fetch_card(cid, args.api_key)
                if delay > 0:
                    time.sleep(delay)
        if updated:
            updated_seen.add(updated)
        # Placeholder prices (e.g. $0.01) and absurd one-day jumps are data
        # errors, not market moves. Quarantine them instead of publishing
        # a fake mover/index step.
        if market is not None and market <= 0.05:
            print("quarantine placeholder price: %s %s" % (cid, market))
            market = None
        if market is not None and card["closes"]:
            prior = sorted(card["closes"], key=lambda cl: cl.get("d", ""))[-1]
            if prior.get("d") == day_offset(as_of, -1) and prior.get("p", 0) > 0.05:
                pct = (market - prior["p"]) / prior["p"] * 100
                if pct > 200 or pct < -80:
                    print("quarantine absurd move: %s %s -> %s (%s%%)" % (cid, prior["p"], market, round(pct, 1)))
                    market = None
        if market is not None:
            card["closes"].append({"d": as_of, "p": round(market, 2), "s": None, "src": "tcgplayer"})
            card["closes"] = card["closes"][-MAX_CLOSES:]
            refreshed += 1
        else:
            failed += 1
        if con.get("why"):
            # R34 fix (Nov 2026): the app validator + UI expect why as
            # {label, reason} (WHY_LABELS: Confirmed/Rumour/Unknown,
            # reason <= 200 chars) — the old code copied the constituents
            # string verbatim, so the first end-to-end run's snapshots
            # were rejected whole by the app validator. Map it: direct
            # evidence -> Confirmed, anything else -> Unknown (nothing
            # in the constituents data is marked Rumour — do not invent
            # one). Reason is the research note truncated at a word
            # boundary to 200 chars; the full note stays in
            # tcg500-constituents.json.
            label = "Confirmed" if con.get("evidenceTier") == "direct" else "Unknown"
            # Research notes stay in constituents; never publish internal
            # evidence text into the app.
            card["why"] = {"label": label, "reason": ""}
        out_cards.append(card)

    if refreshed == 0:
        print("ERROR: no card refreshed — refusing to publish an empty snapshot", file=sys.stderr)
        return 3

    # R34 (Nov 2026, 100-file contract): split published vs waiting. A card
    # with NO closes at all — never priced, not even in the previous
    # snapshot — is excluded from the published file (the app validator
    # rejects empty closes) and counted as waiting; it joins the day it
    # first prices. A card WITH previous closes but no refresh today stays
    # published (the 7-day stale rule below holds it at its last close).
    # Dan's floor (Dec 7, 2026): no sub-$5 cards on the list. They wait
    # outside the published snapshot/index/movers until priced at $5+.
    def latest_price(c):
        closes = sorted(c.get("closes") or [], key=lambda cl: cl.get("d", ""))
        return closes[-1].get("p", 0) if closes else 0
    published_cards = [c for c in out_cards if c.get("closes") and latest_price(c) >= 5]
    waiting_cards = [c for c in out_cards if not c.get("closes") or latest_price(c) < 5]
    waiting_count = len(waiting_cards)
    # Plain-language breakdown for the app explainer (Dec 14, 2026):
    # why each waiting card is out today. Counts must sum to waiting_count.
    waiting_breakdown = {
        "noSalesEvidence": sum(1 for c in waiting_cards if c["id"] in gap_pool_ids),
        "under5": sum(1 for c in waiting_cards if c["id"] not in gap_pool_ids and c.get("closes") and latest_price(c) < 5),
        "noPrice": sum(1 for c in waiting_cards if c["id"] not in gap_pool_ids and not c.get("closes")),
    }
    if waiting_cards:
        # "waiting" means no market price was available for this card on
        # this run — either never priced anywhere yet, or the price fetch
        # failed (pokemontcg.io 5xx) so no price could be confirmed. The
        # two are not distinguished here: a failed fetch is never
        # published as a price, and the card joins the index the day a
        # price is actually observed.
        print("waiting/excluded (no sales evidence, under $5, or no usable price): %s" %
              ", ".join(c["id"] for c in waiting_cards))
    out_cards = published_cards
    if not out_cards:
        print("ERROR: no eligible published cards — refusing to publish", file=sys.stderr)
        return 3

    # Index step: mean % move across cards with a close on as_of and a
    # prior close within 7 days (not necessarily yesterday — a missed
    # run or the Dec 14, 2026 date-stamp correction leaves a gap day;
    # the move is then over that gap, never fabricated per-day).
    # Excluding 7-day-stale cards. First run: base 1000 at launch.
    moves = []
    stale_count = 0
    for card in out_cards:
        closes = sorted(card["closes"], key=lambda cl: cl.get("d", ""))
        if not closes:
            continue
        latest = closes[-1]
        if day_offset(latest["d"], 7) < as_of:
            stale_count += 1
            continue
        today = next((cl for cl in closes if cl["d"] == as_of), None)
        priors = [cl for cl in closes if cl["d"] < as_of and day_offset(cl["d"], 7) >= as_of]
        prior = priors[-1] if priors else None
        if today and prior and today["p"] >= 5 and prior["p"] >= 5:
            pct = (today["p"] - prior["p"]) / prior["p"]
            if -0.8 <= pct <= 2:
                moves.append(pct)
    if args.rebase:
        # Methodology v2, one-shot: restart at 1000.0 with fresh history.
        # Closes were already reset to today only above, so no rail-gap
        # move can leak into tomorrow's math either.
        value = 1000.0
        day_pct = 0.0
        history = [{"d": as_of, "v": 1000.0}]
    elif prev_index and isinstance(prev_index.get("value"), (int, float)) and moves:
        # Same-day re-run guard: if the previous snapshot already stepped
        # for as_of, step from the value BEFORE as_of (history[-2]), never
        # from the already-stepped value — a re-run must not double-step.
        base = prev_index["value"]
        if prev_index.get("asOf") == as_of:
            prior_pts = [pt for pt in (prev_index.get("history") or []) if pt.get("d") != as_of]
            if prior_pts and isinstance(prior_pts[-1].get("v"), (int, float)):
                base = prior_pts[-1]["v"]
        value = round(base * (1 + sum(moves) / len(moves)), 1)
        day_pct = round((value - base) / base * 100, 2)
        history = list(prev_index.get("history") or [])
        history = [p for p in history if p.get("d") != as_of]
        history.append({"d": as_of, "v": value})
        history = history[-120:]
    elif prev_index and isinstance(prev_index.get("value"), (int, float)):
        print("ERROR: no eligible index moves — refusing to reset index", file=sys.stderr)
        return 3
    else:
        value = 1000.0
        day_pct = 0.0
        history = [{"d": as_of, "v": 1000.0}]

    # (2026-11-07 tcg500-layout) Record the price feed's last-update date
    # so the app can say honestly when prices stopped moving: the max
    # TCGplayer updated stamp seen across constituents (format YYYY/MM/DD
    # from pokemontcg.io, ISO date from TCGdex, normalised to YYYY-MM-DD).
    # Index math above is untouched — this is a reporting field only. Null
    # when the API returned no stamp at all (the app then infers staleness
    # from flat closes).
    feed_updated = None
    if updated_seen:
        feed_updated = max(updated_seen).replace("/", "-")
    generated = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Methodology version persists once set: a rebase run bumps it by one
    # (v1 -> v2 on the TCGdex switch) and every later run keeps it (never
    # flip back to "1"); a future rollback rebase would go v2 -> v3.
    method_version = next_method_version(prev_index, args.rebase)
    index = {"generated": generated, "methodologyVersion": method_version, "tcg": "pokemon",
             "asOf": as_of, "value": value, "dayChangePct": day_pct,
             "constituents": len(out_cards), "constituentsTotal": len(constituents),
             "waitingCount": waiting_count, "waitingBreakdown": waiting_breakdown,
             "staleCount": stale_count,
             "feedUpdatedAt": feed_updated, "source": args.source,
             "history": history}
    # Reconstitution disclosure (Dec 14, 2026): when the constituents list
    # was last rebuilt and why, carried forward from the previous index so
    # the disclosure survives daily runs. The reconstitution pass (manual
    # or monthly automation) stamps these fields; the daily builder never
    # invents or drops them.
    for _k in ("reconstitutedOn", "reconstitutionNote"):
        if prev_index and isinstance(prev_index.get(_k), str) and prev_index[_k]:
            index[_k] = prev_index[_k]
    if recon_on:
        index["reconstitutedOn"] = recon_on
        index["reconstitutionNote"] = recon_note
    snaps = {"generated": generated, "tcg": "pokemon", "asOf": as_of, "cards": out_cards}

    os.makedirs(args.out_dir, exist_ok=True)
    for name, doc in (("tcg500-index.json", index), ("tcg500-snapshots.json", snaps)):
        # Validate by re-parsing before the rename, so a bad write never lands.
        text = json.dumps(doc, indent=1)
        json.loads(text)
        tmp = os.path.join(args.out_dir, name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, os.path.join(args.out_dir, name))
    print("asOf=%s source=%s rebase=%s refreshed=%d failed=%d waiting=%d stale=%d value=%s dayPct=%s" %
          (as_of, args.source, args.rebase, refreshed, failed, waiting_count, stale_count, value, day_pct))
    print("tcgplayer updated values seen: %s" % (sorted(updated_seen) or "none"))
    print("feedUpdatedAt=%s" % (feed_updated or "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
