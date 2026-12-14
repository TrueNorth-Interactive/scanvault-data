#!/usr/bin/env python3
"""Monthly reconstitution of the ScanVault Pokemon 100 (TCg500 constituents).

Runs on GitHub Actions on the first Monday of each month (see
.github/workflows/monthly-reconstitution.yml). It rebuilds
tools/tcg500/tcg500-constituents.json -- the top 100 Pokemon cards by
90-day traded value -- from the just-ended month's public sales data,
with NO agent in the loop. Deterministic rules make the ranking calls;
a human reviews the committed report afterwards, they do not gate it.

Data sources (all public, no keys, no accounts):
  1. TCGplayer Seller Blog, "Top Selling Pokemon Cards on TCGplayer:
     <Month> <Year>" -- two downloadable CSVs (cards $50+ and cards
     $1-$50), each 100 rows ranked by total copies sold that month,
     with average sale price. PRIMARY signal. Hard dependency: if the
     post or either CSV is unreachable, or the CSVs yield too few
     usable rows, the script exits non-zero and writes NOTHING.
     NOTE: the CSVs carry no copies-sold counts, only the copies-sold
     RANK and the average price. No traded-value dollar figure can be
     computed from them; the ranking below uses rank order (copies
     order) and average price only, and says so in every evidence
     string ("Copies-sold rank, not GMV").
  2. TCGplayer Seller Blog, top-selling SETS report (GMV ranking) --
     cross-check only. Best effort: if it cannot be found or fetched,
     the run continues without it (warned in the report).
  3. Hoshino Pokemon Market Report (hoshino.com/market-report/YYYY-MM,
     edition = the month after the covered month) -- cross-check and
     evidence annotations only (its most-traded table is dominated by
     Japanese printings and is NEVER mapped onto English cards).
     Best effort: skipped with a warning if unreachable.

Ranking rule (deterministic, layered -- mirrors the hand passes):
  Let F50 = fresh cards from the $50+ CSV (copies-rank order),
  F1 = fresh cards from the $1-$50 CSV (copies-rank order),
  A = carried cards with evidenceTier "direct" that appear in F50,
      kept in their current relative order,
  B = ADMITTED new cards from F50, in CSV rank order,
  C = all other carried cards, in their current relative order,
  D = ADMITTED new cards from F1, in CSV rank order.
  Final list = A + B + C + D, truncated to exactly 100 by dropping
  from the bottom of C (never from A/B/D; if admissions alone
  overflow the list, D is trimmed from the bottom first, then B).

  Eligibility gate (Dec 14, 2026 -- the 43-of-100 lesson): after the
  ranking, every entry must be COUNTABLE by the daily builder, or it
  is dropped and the slot backfilled. Dropped: gap-pool placeholders
  ("GAP POOL ONLY" why) with no fresh $50+ evidence this month;
  cards whose current TCGdex market price is under the $5 floor;
  cards with no usable market price and no fresh $50+ evidence
  (a fresh $50+ card with a feed price gap stays, honestly waiting
  -- e.g. Mew ex 30th #152). A gap-pool card WITH fresh $50+
  evidence is promoted: direct tier, fresh evidence replaces the
  placeholder note. Backfill order: eligible carried cards cut by
  the C truncation, then fresh $50+ rows in copies-rank order
  (verified price >= $5), then fresh $1-$50 rows with avg >= $5
  (verified price >= $5). Prices are fetched for every current and
  fresh card before ranking; a transport failure keeps the card
  (never drop on a network error), but if over a quarter of price
  fetches fail the run aborts and writes nothing.
  Carried cards keep their existing evidence (with a fresh-signal
  sentence appended where the month's CSVs mention them); new cards
  get fresh evidence only. New $50+ cards are "direct" tier; new
  $1-$50 cards are "partial" tier. A card's observed90d is carried
  forward where the previous file had one; new cards have none (no
  copies counts exist to compute one from -- never invent it).

  Admission (the judgment call, made deterministic): the CSVs list
  200 cards by copies sold, but most have trivial traded value --
  admitting all of them floods the list (first dry run: 94 new
  cards, only 28/100 ids matching the hand-built list). A new card
  is admitted only if it clears a traded-value bar calibrated on
  the December 2026 hand pass (30 in / 30 out):
    $50+ band: the card's set is in the top 15 sets by GMV and its
      average sale price is >= $55. (December: this admits 17 of
      the hand pass's 18 $50+ cards -- the miss is Obsidian Flames
      Charizard ex, whose set is not GMV-hot -- with 6 false
      positives, all defensible cards from hot sets.)
    $1-$50 band: copies-sold rank <= 5. (December: all 5 top-5
      cheap cards were admitted by the hand pass; ranks 6+ were
      all rejected. The #1 most-copied card at ~$2 can still be
      worth thousands of dollars in traded value.)
  If the sets GMV report is unavailable, the $50+ fallback is
  avg >= $55 and (rank <= 30 or avg >= $140) -- on December data
  it captures the same 17/18 with the same 6 false positives.
  With this rule the December dry run admits ~28 new cards and
  matches the hand-built list on ~94/100 ids (the residual gap is
  the hand pass's Hoshino-only cards and its judgment calls -- see
  "What the automation CAN'T do" in the completion report).

Identity resolution (no guessing):
  Each CSV row (name + set) is resolved to a TCGdex card via the
  TCGdex set list + set card list, then to a pokemontcg.io id via
  the committed id-map (reverse lookup), pokemontcg.io verification,
  or the deterministic set-part converter. A row that cannot be
  resolved is skipped with a warning; if too many rows fail, the
  run fails WITHOUT writing anything. pokemontcg.io verification
  is retried (it 500/502-storms); its ids are unpadded (me6-88,
  not me6-088 -- the December hand file pads them, and me6-088
  404s on pokemontcg.io, so the automation follows the API and
  the id-map keeps both forms working on the TCGdex rail). One
  exception: the 30th Classic Collection, where TCGdex localIds
  (001, 029, 030) do NOT match pokemontcg.io numbers (4, 149,
  203) -- those resolve through a committed mapping built by
  aligning both APIs' 30-card lists by name (TDX_30TH_C_MAP);
  an unmapped 30th-c card whose verification fails is skipped
  rather than shipping a converter id that is wrong.
  Image URLs are HEAD-checked. A clean HTTP 404 on the image is
  NOT a failure: the TCGdex asset CDN genuinely has no art file
  for whole sets (verified 2026-12-06: 22 of the 100 LIVE
  constituents' images 404, including 151, Ascended Heroes,
  Black Bolt and Prismatic Evolutions -- and the December hand
  pass shipped those same URLs). The card's identity is verified
  independently of its art; the gap is recorded in the card's
  evidence and in the report, and the card is kept on traded
  value. Only a transport failure (no HTTP answer after retries)
  or a missing image URL fails resolution -- a hard gate on
  image-200 would fail every monthly run that adds any card from
  an image-less set, which defeats the automation's purpose.

Exit codes: 0 success; 2 bad input (missing files / bad args);
3 no usable fresh data (CSV gate); 1 any other failure. On any
non-zero exit NOTHING is written -- the previous files stay live
and the workflow opens a data-refresh-failure issue.

Usage (dry run -- writes to --out-dir only, never touches live files):
  python3 tools/tcg500/reconstitute-monthly.py --month 2026-11 \
    --prev-file /tmp/tcg500-nov-constituents.json \
    --dry-run --out-dir /tmp/recon-test
Normal mode (workflow): writes tools/tcg500/tcg500-constituents.json,
tools/tcg500/tcg500-tcgdex-ids.json and
tools/tcg500/reconstitution-YYYY-MM.md under --repo-dir.
"""
import argparse
import csv
import datetime
import http.client
import io
import json
import os
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "Chrome/120.0 Safari/537.36"}
TCG_BLOG = "https://seller.tcgplayer.com"
TCGDEX_API = "https://api.tcgdex.net/v2/en"
POKEMONTCG_API = "https://api.pokemontcg.io/v2"
HOSHINO_REPORT = "https://hoshino.com/market-report/%s"

REQUIRED_FIELDS = ["rank", "draftRank", "id", "name", "number", "set",
                   "setId", "rarity", "image", "evidenceTier", "evidence",
                   "evidenceSource", "why"]
MIN_CSV_ROWS_PER_BAND = 50
MIN_RESOLVED_TOTAL = 100

# TCGplayer set name (after stripping the "XX:" prefix) -> TCGdex set
# name, for names the automatic match cannot pair up. Keys are
# normalised (lowercase, non-alphanumerics removed).
SET_NAME_OVERRIDES = {
    "megaevolutionpromo": "MEP Black Star Promos",
    "30thcelebrationclassiccollection": "30th Classic Collection",
    "miscellaneouscardsproducts": "Miscellaneous Promos",
    "scarletviolet151": "151",
    "pokemongo": "Pokémon GO",
    "brilliantstarstrainergallery": "Brilliant Stars Trainer Gallery",
    "crownzenithgalariangallery": "Crown Zenith Galarian Gallery",
    "shiningfatesshinyvault": "Shining Fates Shiny Vault",
    "scarletvioletpromocards": "SVP Black Star Promos",
    "swordshieldpromocards": "SWSH Black Star Promos",
    "scarletvioletbaseset": "Scarlet & Violet",
    "smpromos": "SM Black Star Promos",
    "xypromos": "XY Black Star Promos",
}
# TCGdex localId -> pokemontcg.io id for the 30th Celebration Classic
# Collection (TCGdex set "30th-c", pokemontcg set "me55c"). This set
# is numbered differently by the two sources (TCGdex 001-030 dense;
# pokemontcg sparse numbers from the full 30th Celebration set, e.g.
# TCGdex 029 = pokemontcg 149), so the converter cannot derive it.
# Built 2026-12-06 by aligning both APIs' 30-card lists by name.
# The two Darkrai & Cresselia LEGEND halves align in ascending
# order (019 -> 99, 020 -> 100); Palkia (022) is Palkia LV.X (106p).
TDX_30TH_C_MAP = {
    "001": "me55c-4", "002": "me55c-5", "003": "me55c-11",
    "004": "me55c-11g", "005": "me55c-18", "006": "me55c-19",
    "007": "me55c-25", "008": "me55c-33", "009": "me55c-41",
    "010": "me55c-43", "011": "me55c-47", "012": "me55c-50",
    "013": "me55c-57", "014": "me55c-58", "015": "me55c-69",
    "016": "me55c-85", "017": "me55c-89", "018": "me55c-94",
    "019": "me55c-99", "020": "me55c-100", "021": "me55c-101",
    "022": "me55c-106p", "023": "me55c-106m", "024": "me55c-106",
    "025": "me55c-108", "026": "me55c-114", "027": "me55c-123",
    "028": "me55c-138", "029": "me55c-149", "030": "me55c-203",
}
# TCGdex set id -> pokemontcg.io set part, for sets the general
# converter cannot derive.
TDX_TO_PTCG_SET = {
    "30th": "me55",
    "30th-c": "me55c",
    "sv10.5b": "zsv10pt5",
}
# TCGdex set id -> display set name used in the constituents file,
# where it differs from the TCGdex set name.
SET_DISPLAY_NAMES = {
    "mep": "Mega Evolution Promo",
    "miscp": "Miscellaneous Cards & Products",
}
RARITY_TITLES = {
    "special illustration rare": "Special Illustration Rare",
    "illustration rare": "Illustration Rare",
    "hyper rare": "Hyper Rare",
    "double rare": "Double Rare",
    "special energy": "Special Energy",
    "ace spec rare": "ACE SPEC Rare",
}
# Rarity order for breaking same-name ties (higher wins).
RARITY_RANK = {
    "special illustration rare": 6, "hyper rare": 5,
    "illustration rare": 4, "ultra rare": 3, "double rare": 2,
    "rare holo": 1, "rare": 1,
}
# TCGdex tcgplayer variant keys, in the builder's pick order.
TCGDEX_TPKEYS = ["normal", "holofoil", "reverseHolofoil",
                 "reverse-holofoil", "1stEditionHolofoil"]


def market_price(card):
    """TCGdex tcgplayer market price (USD) for a card payload, or None."""
    pr = (card.get("pricing") or {}).get("tcgplayer") or {}
    for k in TCGDEX_TPKEYS:
        v = pr.get(k) or {}
        if isinstance(v, dict) and v.get("marketPrice") is not None:
            try:
                return float(v["marketPrice"])
            except (TypeError, ValueError):
                continue
    return None


def log(msg):
    print(msg, flush=True)


def warn(msg):
    print("WARN: %s" % msg, file=sys.stderr, flush=True)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _read_resumable(resp, url, timeout):
    """Read a response body, resuming with Range requests if the
    connection drops mid-body (urllib + some proxies truncate large
    responses). Returns the full body bytes. Any failure that cannot
    be resumed here propagates to the caller's retry loop."""
    try:
        return resp.read()
    except http.client.IncompleteRead as e:
        partial = e.partial or b""
        total = len(partial) + (e.expected or 0)
        if total <= len(partial):
            raise
        for _ in range(4):
            req = urllib.request.Request(
                url, headers=dict(UA, Range="bytes=%d-" % len(partial)))
            with urllib.request.urlopen(req, timeout=timeout) as r2:
                if r2.status == 206:
                    crange = r2.headers.get("Content-Range") or ""
                    if not crange.startswith("bytes %d-" % len(partial)):
                        raise ValueError(
                            "Range resume returned unexpected Content-Range %r" % crange)
                    try:
                        partial += r2.read()
                    except http.client.IncompleteRead as e2:
                        # Continuation chunk: appending is correct.
                        partial += e2.partial or b""
                    if len(partial) >= total:
                        return partial
                    continue
                # Server ignored Range: this is a fresh full body.
                # Read it on its own (with its own resume logic),
                # discarding the stale partial.
                return _read_resumable(r2, url, timeout)
        raise http.client.IncompleteRead(partial, total - len(partial))


def http_get(url, timeout=30, retries=2):
    """GET with a browser UA; follows redirects; returns (bytes, final_url)."""
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return _read_resumable(resp, url, timeout), resp.geturl()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503) and attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except (http.client.IncompleteRead, http.client.RemoteDisconnected,
                ConnectionResetError, socket.timeout, TimeoutError) as e:
            # Transient transport failure: retry with backoff.
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise last


def http_head_status(url, timeout=15):
    """HEAD request; returns the HTTP status code, or None on transport
    failure after retries. A clean 404 is a real answer, not a
    transport failure -- see the image-note in the module docstring.
    5xx / 429 are transient (the TCGdex CDN and the egress proxy
    both flap): retried with backoff before giving up."""
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA, method="HEAD")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 * (attempt + 1))
                continue
            return e.code
        except Exception:
            time.sleep(1 * (attempt + 1))
            continue
    return None


def http_json(url, timeout=30, retries=2):
    data, _ = http_get(url, timeout=timeout, retries=retries)
    return json.loads(data.decode("utf-8"))


def month_label(ym):
    y, m = ym.split("-")
    return "%s %s" % (datetime.date(int(y), int(m), 1).strftime("%B"), y)


def short_month_label(ym):
    y, m = ym.split("-")
    return "%s %s" % (datetime.date(int(y), int(m), 1).strftime("%b"), y)


def prev_month(today=None):
    today = today or datetime.date.today()
    first = today.replace(day=1)
    prev = first - datetime.timedelta(days=1)
    return "%04d-%02d" % (prev.year, prev.month)


def add_month(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    m += 1
    if m == 13:
        y, m = y + 1, 1
    return "%04d-%02d" % (y, m)


# ---------------------------------------------------------------- TCGplayer

def find_cards_post(ym):
    """Locate the Seller Blog post for the month. Primary: construct the
    slug (top-selling-pokemon-cards-on-tcgplayer-<month>-<year>).
    Fallback: scan the blog index for a matching link. Returns the post
    URL or None."""
    month_name = datetime.date(int(ym[:4]), int(ym[5:7]), 1).strftime("%B").lower()
    slug = ("top-selling-pok" + "%C3%A9" + "mon-cards-on-tcgplayer-%s-%s"
            % (month_name, ym[:4]))
    url = "%s/blog/%s" % (TCG_BLOG, slug)
    try:
        data, _ = http_get(url)
        if b"Download Top Selling Report" in data:
            return url
        warn("constructed post URL %s did not contain the CSV links" % url)
    except Exception as e:
        warn("constructed post URL %s failed: %s" % (url, e))
    try:
        data, _ = http_get("%s/blog/rss.xml" % TCG_BLOG)
        rss = data.decode("utf-8", "replace")
        for link in re.findall(r"<link>([^<]+)</link>", rss):
            if "top-selling-pok" in link and month_name in link.lower() \
                    and "cards-on-tcgplayer" in link:
                try:
                    d2, _ = http_get(link)
                    if b"Download Top Selling Report" in d2:
                        return link
                except Exception:
                    continue
    except Exception as e:
        warn("RSS scan failed: %s" % e)
    return None


def extract_csv_links(post_html):
    """Return (url_50plus, url_1to50) download links from the post HTML,
    or (None, None). The links are bit.ly short links; the caller
    follows redirects to the CSVs."""
    anchors = re.findall(r'<a\s+[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                         post_html, re.DOTALL | re.IGNORECASE)
    out = {}
    for href, inner in anchors:
        text = re.sub(r"<[^>]+>", "", inner)
        text = re.sub(r"\s+", " ", text).strip()
        if "Download Top Selling Report" not in text:
            continue
        if "$50 or More" in text:
            out["50+"] = href
        elif "$1 to $50" in text:
            out["1-50"] = href
    return out.get("50+"), out.get("1-50")


def download_csv(url, band):
    data, final = http_get(url)
    text = data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    fields = [ (f or "").strip().lower() for f in (reader.fieldnames or []) ]
    need = ["rank", "product name", "set name", "average sale price"]
    if not all(any(n in f for f in fields) for n in need):
        raise ValueError("CSV for band %s has unexpected columns: %s" % (band, reader.fieldnames))
    rows = []
    for r in reader:
        name = (r.get("Product Name") or r.get("product name") or "").strip()
        setn = (r.get("Set Name") or r.get("set name") or "").strip()
        avg = (r.get("Average Sale Price") or r.get("average sale price") or "").strip()
        rank = (r.get("Rank") or r.get("rank") or "").strip()
        if not name or not setn:
            continue
        try:
            avgf = float(avg.replace("$", "").replace(",", ""))
            ranki = int(rank)
        except ValueError:
            continue
        rows.append({"band": band, "rank": ranki, "name": name,
                     "set": setn, "avg": avgf})
    return rows


def fetch_sets_report(ym):
    """Best-effort: find the top-selling-sets post and its CSV.
    Returns {normalised set name: gmv rank} or {} on any failure."""
    try:
        # The blog index is JS-rendered; the RSS feed lists the recent
        # posts server-side, including the sets post.
        data, _ = http_get("%s/blog/rss.xml" % TCG_BLOG)
        rss = data.decode("utf-8", "replace")
        post = None
        for link in re.findall(r"<link>([^<]+)</link>", rss):
            if "top-selling-pok" in link and "sets-right-now" in link:
                post = link
                break
        if not post:
            warn("sets report post not found in RSS feed; continuing without set GMV ranks")
            return {}, None
        d2, _ = http_get(post)
        html2 = d2.decode("utf-8", "replace")
        csv_url = None
        for href, inner in re.findall(r'<a\s+[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                                      html2, re.DOTALL | re.IGNORECASE):
            text = re.sub(r"<[^>]+>", "", inner)
            if "Download" in text and ("Set Report" in text or "Pokémon Set Report" in text):
                csv_url = href
                break
        if not csv_url:
            warn("sets report CSV link not found in post; continuing without set GMV ranks")
            return {}, None
        data3, _ = http_get(csv_url)
        reader = csv.DictReader(io.StringIO(data3.decode("utf-8-sig")))
        ranks = {}
        window = None
        for r in reader:
            s = (r.get("Set") or "").strip()
            rk = (r.get("Rank") or "").strip()
            if s and rk.isdigit():
                # key by the prefix-stripped name, the same form the
                # ranking code looks up (e.g. "ME: 30th Celebration"
                # -> "30thcelebration")
                stripped = re.sub(r"^[A-Z]{1,5}\d*(?:\.\d+)?\s*:\s*", "", s).strip()
                ranks[norm(stripped)] = int(rk)
        # window from the post text, e.g. "between October 21 and November 19, 2026"
        m = re.search(r"between ([A-Z][a-z]+ \d+ and [A-Z][a-z]+ \d+, \d{4})", html2)
        window = m.group(1) if m else None
        log("Sets GMV report: %d sets ranked%s" % (len(ranks), (" (window %s)" % window) if window else ""))
        return ranks, window
    except Exception as e:
        warn("sets report fetch failed (%s); continuing without set GMV ranks" % e)
        return {}, None


def fetch_hoshino(edition_ym):
    """Best-effort: fetch the Hoshino monthly market report for the
    edition month (the month after the covered month). Returns a dict
    with report-level facts and any 'dearest Raw Near Mint card'
    sentences, or {} on failure."""
    url = HOSHINO_REPORT % edition_ym
    try:
        data, _ = http_get(url)
        html = data.decode("utf-8", "replace")
        text = re.sub(r"<[^>]+>", " ", html)
        text = re.sub(r"\s+", " ", text)
        out = {"url": url, "edition": edition_ym}
        m = re.search(r"([\d,]+)\s*Recorded sales", text)
        if m:
            out["recorded_sales"] = m.group(1)
        m = re.search(r"(\d+)\s*Venues", text)
        if m:
            out["venues"] = m.group(1)
        # "New set X (English, released ...): N recorded sales ...; its
        # dearest Raw Near Mint card was Y at a median $Z."
        dearest = []
        for m in re.finditer(
                r"New set ([^:()]+?)\s*\(English[^)]*\):\s*([\d,]+) recorded sales[^.;]*;"
                r"[^.;]*?dearest Raw Near Mint card was (.+?) at a median \$([\d,.]+)",
                text):
            dearest.append({"set": m.group(1).strip(), "sales": m.group(2),
                            "card": m.group(3).strip(), "median": m.group(4)})
        out["dearest_raw_nm"] = dearest
        # Most-traded table is Japanese-printing dominated: record only
        # its top card as a demand signal, never as an English identity.
        m = re.search(r"The most-traded card was (.+?) with ([\d,]+) recorded sales", text)
        if m:
            out["most_traded"] = {"card": m.group(1).strip(), "sales": m.group(2)}
        log("Hoshino %s edition: %s recorded sales, %s venues, %d dearest-raw-NM notes"
            % (edition_ym, out.get("recorded_sales", "?"), out.get("venues", "?"),
               len(dearest)))
        return out
    except Exception as e:
        warn("Hoshino report %s unreachable (%s); continuing without it" % (url, e))
        return {}

# ---------------------------------------------------------------- TCGdex

class TCGdex:
    def __init__(self, delay=0.3):
        self.delay = delay
        self.sets = None            # list of {id, name}
        self.set_by_norm = {}
        self.set_detail = {}        # set id -> payload
        self.card_detail = {}       # tdx id -> payload

    def _pace(self):
        if self.delay:
            time.sleep(self.delay)

    def load_sets(self):
        if self.sets is None:
            self.sets = http_json("%s/sets" % TCGDEX_API)
            for s in self.sets:
                self.set_by_norm[norm(s.get("name"))] = s
        return self.sets

    # TCGplayer set-code prefix -> the promo set it belongs to
    # ("SV: Scarlet & Violet Promo Cards" is the SVP Black Star Promos,
    # NOT the base Scarlet & Violet set).
    PROMO_SET_BY_PREFIX = {
        "SV": "svp", "SWSH": "swshp", "SM": "smp", "XY": "xyp",
        "BW": "bwp", "ME": "mep", "DP": "dpp", "HGSS": "hgssp",
    }

    def map_set_name(self, tcg_set_name):
        """TCGplayer set name -> TCGdex set id, or None. Fail-safe:
        anything it cannot pair up returns None (the row is skipped
        with a warning) rather than guessing a wrong set."""
        self.load_sets()
        # TCGplayer prefixes look like "ME06:", "SV10:", "SWSH09:",
        # "ME:" -- and older rows use "XY - " with a dash.
        m = re.match(r"^([A-Z]{1,5})\d*(?:\.\d+)?\s*[-:]\s*(.*)$", tcg_set_name)
        prefix, stripped = (m.group(1), m.group(2).strip()) if m \
            else (None, tcg_set_name.strip())
        key = norm(stripped)
        if key.endswith("promocards") and prefix in self.PROMO_SET_BY_PREFIX:
            return self.PROMO_SET_BY_PREFIX[prefix]
        if key in SET_NAME_OVERRIDES:
            target = norm(SET_NAME_OVERRIDES[key])
            if target in self.set_by_norm:
                return self.set_by_norm[target]["id"]
        if key in self.set_by_norm:
            return self.set_by_norm[key]["id"]
        return None

    def set_cards(self, set_id):
        if set_id not in self.set_detail:
            self._pace()
            self.set_detail[set_id] = http_json("%s/sets/%s" % (TCGDEX_API, set_id))
        return self.set_detail[set_id]

    def serie_id(self, set_id):
        """Series id for a set (e.g. 'me' for Delta Reign), for building
        asset image URLs."""
        detail = self.set_cards(set_id)
        serie = detail.get("serie") or {}
        return serie.get("id") or ""

    def card(self, tdx_id):
        if tdx_id not in self.card_detail:
            self._pace()
            self.card_detail[tdx_id] = http_json("%s/cards/%s" % (TCGDEX_API, tdx_id))
        return self.card_detail[tdx_id]


def parse_product_name(product):
    """'Umbreon ex - 110 (30th Celebration)' -> ('Umbreon ex', '110').
    'Lugia' -> ('Lugia', None). 'Mew ex - 152/128' -> ('Mew ex', '152').
    'Charizard VSTAR - SWSH262' -> ('Charizard VSTAR', 'SWSH262')."""
    # A trailing parenthetical that is a bare collector number IS the
    # number ("Dragonite (4)", "Snorlax (11)", "Mew (9)") -- stripping
    # it left same-name vintage rows unresolvable (Dec 14, 2026).
    # Descriptor parentheticals ("(Full Art)", "(Secret)") strip.
    m_num = re.match(r"^(.*?)\s+\((\d+)\)\s*$", product.strip())
    if m_num:
        return m_num.group(1).strip(), m_num.group(2)
    p = re.sub(r"\s+\([^)]*\)\s*$", "", product).strip()
    m = re.match(r"^(.*?)\s+-\s*([A-Za-z]*\d+[A-Za-z0-9]*)(?:/\d+)?$", p)
    if m:
        return m.group(1).strip(), m.group(2)
    return p, None


def local_id_matches(local_id, number):
    if local_id is None or number is None:
        return False
    if local_id == number:
        return True
    try:
        return int(local_id) == int(number)
    except ValueError:
        return False


def reverse_set_part(tdx_set_id):
    """TCGdex set id -> pokemontcg.io set part."""
    if tdx_set_id in TDX_TO_PTCG_SET:
        return TDX_TO_PTCG_SET[tdx_set_id]
    m = re.match(r"^(sv|me)(\d+)(?:\.(\d+))?$", tdx_set_id)
    if m:
        return m.group(1) + str(int(m.group(2))) + \
            ("pt%s" % m.group(3) if m.group(3) else "")
    return tdx_set_id


def title_rarity(raw, category):
    if category == "Trainer":
        return "Trainer"
    if not raw:
        return "Unknown"
    low = raw.strip().lower()
    if low in RARITY_TITLES:
        return RARITY_TITLES[low]
    return " ".join(w.capitalize() for w in low.split())


class Resolver:
    """Resolves CSV rows to (pokemontcg id, TCGdex card payload).

    Fast path for carried cards: the id-map reverse lookup (or a
    pokemontcg.io check) identifies them without any per-card fetch --
    carried entries keep their existing fields anyway, so only the id
    matters. Per-card fetches (TCGdex card detail + image HEAD check)
    run ONLY for genuinely new cards. This keeps a 200-row month to
    roughly 150 requests instead of 600+."""

    def __init__(self, tcgdex, id_map, current_ids, delay=0.3):
        self.tdx = tcgdex
        self.id_map = id_map or {}
        self.rev_map = {v: k for k, v in self.id_map.items()}
        self.current_ids = set(current_ids or set())
        self.delay = delay
        self.unresolved = []   # (row, reason)
        self.skipped = 0

    def _pace(self):
        if self.delay:
            time.sleep(self.delay)

    def resolve_row(self, row):
        """Returns a dict with identity fields, or None (unresolved)."""
        name, number = parse_product_name(row["name"])
        set_id = self.tdx.map_set_name(row["set"])
        if not set_id:
            self.unresolved.append((row, "set %r not mappable to a TCGdex set" % row["set"]))
            return None
        try:
            detail = self.tdx.set_cards(set_id)
        except Exception as e:
            self.unresolved.append((row, "TCGdex set %s fetch failed: %s" % (set_id, e)))
            return None
        cards = detail.get("cards") or []
        hit = None
        hit_detail = None
        if number is not None:
            by_num = [c for c in cards if local_id_matches(c.get("localId"), number)]
            if len(by_num) == 1:
                hit = by_num[0]
            elif len(by_num) > 1:
                same = [c for c in by_num if norm(c.get("name")) == norm(name)]
                if len(same) == 1:
                    hit = same[0]
                elif len(same) > 1:
                    hit, hit_detail = self._disambiguate(same, row["avg"])
        if hit is None:
            by_name = [c for c in cards if norm(c.get("name")) == norm(name)]
            if len(by_name) == 1:
                hit = by_name[0]
            elif len(by_name) > 1:
                hit, hit_detail = self._disambiguate(by_name, row["avg"])
        if hit is None:
            self.unresolved.append((row, "no unique card in TCGdex set %s for name %r number %r"
                                    % (set_id, name, number)))
            return None
        tdx_id = hit["id"]
        set_name = SET_DISPLAY_NAMES.get(set_id) or detail.get("name") or row["set"]
        # Image: the API's image field is null for newer/promo sets
        # (mep, 30th-c, miscp), but the asset files exist -- build the
        # URL from serie/set/localId exactly as the builder does.
        serie = self.tdx.serie_id(set_id)
        local = hit.get("localId") or ""
        constructed = ("https://assets.tcgdex.net/en/%s/%s/%s" % (serie, set_id, local)
                       if serie and local else "")
        image = hit.get("image") or constructed
        # Fast path: the committed id-map already knows this card.
        if tdx_id in self.rev_map:
            pid = self.rev_map[tdx_id]
            return self._carried_dict(pid, hit, set_name, image, True, row["set"])
        # Second path: pokemontcg.io verification (handles numbering
        # gaps like TCGdex 30th-c-029 vs pokemontcg me55c-149).
        ptcg_id, ptcg_number, verified = self.pokemontcg_id(tdx_id, number, name, set_id)
        if ptcg_id is None:
            self.unresolved.append((row, "pokemontcg.io verification failed for 30th Classic "
                                    "numbering gap -- cannot derive a safe id"))
            return None
        if ptcg_id in self.current_ids:
            return self._carried_dict(ptcg_id, hit, set_name, image, verified, row["set"])
        # Genuinely new card: full detail + image check. The card
        # fetch gets one resolver-level retry on top of http_get's
        # own retries -- the egress proxy drops connections in
        # bursts, and a single dropped fetch must not lose a card
        # (December dry run: Mega Gardevoir/Lucario ex lost this way).
        card = hit_detail
        if card is None:
            last_exc = None
            for _attempt in range(2):
                try:
                    card = self.tdx.card(tdx_id)
                    break
                except Exception as e:
                    last_exc = e
                    time.sleep(5)
            if card is None:
                self.unresolved.append((row, "TCGdex card %s fetch failed: %s" % (tdx_id, last_exc)))
                return None
        if norm(card.get("name")) != norm(name):
            self.unresolved.append((row, "TCGdex card %s name %r != CSV name %r"
                                    % (tdx_id, card.get("name"), name)))
            return None
        image = card.get("image") or image
        if not image:
            self.unresolved.append((row, "no image URL for %s" % tdx_id))
            return None
        status = http_head_status(image)
        image_missing = False
        if status == 404:
            # The card is real and correctly identified; the TCGdex
            # CDN simply has no art file for it (whole sets are
            # missing -- 22 of the 100 live images 404 on 2026-12-06).
            # Record the gap, do not drop the card: the ranking is
            # about traded value, not art availability.
            image_missing = True
        elif status != 200:
            self.unresolved.append((row, "image URL %s check failed (status %s)"
                                    % (image, status)))
            return None
        return {
            "id": ptcg_id,
            "tdx_id": tdx_id,
            "name": card.get("name") or name,
            "number": ptcg_number or card.get("localId") or number or "",
            "set": set_name,
            "csv_set": row["set"],
            "setId": ptcg_id.rsplit("-", 1)[0] if "-" in ptcg_id else set_id,
            "rarity": title_rarity(card.get("rarity"), card.get("category")),
            "image": image,
            "verified_ptcg": verified,
            "image_missing": image_missing,
        }

    def _disambiguate(self, cands, avg):
        """Several cards in one set share a name (e.g. three Raikou ex
        in Delta Reign). Pick by TCGdex market price closest to the
        CSV average price -- the CSV average IS a market price. Falls
        back to rarity order; returns (hit, card_detail) or (None, None)
        when the call cannot be made cleanly."""
        scored = []
        for c in cands:
            try:
                card = self.tdx.card(c["id"])
            except Exception:
                continue
            mp = market_price(card)
            rar = RARITY_RANK.get((card.get("rarity") or "").strip().lower(), 0)
            scored.append((c, card, mp, rar))
        if not scored:
            return None, None
        with_price = [s for s in scored if s[2] is not None]
        if with_price:
            with_price.sort(key=lambda t: abs(t[2] - avg))
            best = with_price[0]
            if len(with_price) == 1 or \
                    abs(with_price[1][2] - avg) > 1.2 * abs(best[2] - avg):
                return best[0], best[1]
        scored.sort(key=lambda t: -t[3])
        if len(scored) == 1 or scored[0][3] > scored[1][3]:
            return scored[0][0], scored[0][1]
        return None, None

    def _carried_dict(self, pid, hit, set_name, image, verified, csv_set=""):
        # Carried entries keep their existing fields; only the id, the
        # set name (for the GMV lookup) and the name (for Hoshino
        # notes) are used downstream. Rarity/image are placeholders.
        return {
            "id": pid,
            "tdx_id": hit["id"],
            "name": hit.get("name") or "",
            "number": pid.rsplit("-", 1)[1] if "-" in pid else hit.get("localId") or "",
            "set": set_name,
            "csv_set": csv_set,
            "setId": pid.rsplit("-", 1)[0] if "-" in pid else "",
            "rarity": "Unknown",
            "image": image,
            "verified_ptcg": verified,
        }

    def pokemontcg_id(self, tdx_id, csv_number, name, set_id):
        """Derive the pokemontcg.io id for a TCGdex card id.
        Returns (ptcg_id, number, verified)."""
        if tdx_id in self.rev_map:
            pid = self.rev_map[tdx_id]
            return pid, pid.rsplit("-", 1)[1] if "-" in pid else "", True
        set_part = reverse_set_part(set_id)
        local = tdx_id.rsplit("-", 1)[1] if "-" in tdx_id else tdx_id
        # 30th Classic Collection: the committed mapping (above) is
        # authoritative -- no API call needed, and the converter
        # would produce a wrong id.
        if set_id == "30th-c" and local in TDX_30TH_C_MAP:
            mapped = TDX_30TH_C_MAP[local]
            return mapped, mapped.rsplit("-", 1)[1], True
        # Sets pokemontcg.io does not carry (promos): the TCGdex id IS
        # the constituent id, exactly as the hand passes did.
        if set_part in ("mep", "miscp"):
            return tdx_id, local, False
        candidate = "%s-%s" % (set_part, local)
        # One search call, retried: the API is flaky (500/502 storms)
        # and a single failed verification ships a converter id that
        # can be WRONG -- TCGdex localId 029 is pokemontcg me55c-149
        # (Lugia), and pokemontcg numbers are unpadded (me6-88, not
        # me6-088). Retries usually land the true id; a failure here
        # is still only a warning -- the TCGdex rail is primary and
        # the builder resolves via the id-map -- but the evidence
        # note says NOT verified so a human can spot it.
        try:
            self._pace()
            q = "name:\"%s\" set.id:%s" % (name, set_part)
            payload = http_json("%s/cards?q=%s" % (POKEMONTCG_API, urllib.parse.quote(q)),
                                timeout=15, retries=3)
            rows = payload.get("data") or []
            if len(rows) == 1:
                return rows[0]["id"], rows[0].get("number") or local, True
            if csv_number:
                same = [r for r in rows
                        if str(r.get("number")) == str(csv_number)
                        or (str(r.get("number") or "").lstrip("0") == csv_number.lstrip("0"))]
                if len(same) == 1:
                    return same[0]["id"], same[0].get("number") or local, True
        except Exception:
            pass
        if set_id == "30th-c":
            # TCGdex localIds (001, 029, 030) do NOT match pokemontcg.io
            # numbers (4, 149, 203) for this set -- a converter id would
            # be wrong, not just unverified. Fail the row instead of
            # shipping a wrong id (top-25 rows fail the run loudly).
            return None, "", False
        return candidate, local, False


# ---------------------------------------------------------------- Ranking

# Admission rule (calibrated on the December 2026 hand pass; see the
# module docstring). A fresh card enters the top 100 only if:
#   $50+ band: its set is in the top GMV_HOT_SETS sets by GMV and its
#     average sale price is >= MIN_AVG_50PLUS, OR
#   $1-$50 band: its copies-sold rank is <= CHEAP_BAND_MAX_RANK.
# Everything else is carried forward in current relative order.
# Fallback when the sets GMV report is unavailable: $50+ admits on
# avg >= MIN_AVG_50PLUS and (rank <= 30 or avg >= 140).
GMV_HOT_SETS = 15
MIN_AVG_50PLUS = 55.0
CHEAP_BAND_MAX_RANK = 5

# TCGdex set name -> sets-report name, for the few sets whose names
# differ between the two sources ("151" vs "Scarlet & Violet 151").
# The CSV set name is tried first (see gmv_rank_for), so this is
# only a backstop.
GMV_SET_ALIASES = {
    "151": "Scarlet & Violet 151",
    "30th Classic Collection": "30th Celebration Classic Collection",
}


def gmv_rank_for(row, set_gmv):
    """GMV rank of a resolved row's set, or None. Tries the raw CSV
    set name (prefix-stripped), then the TCGdex set name, then the
    alias table -- the three sources name sets differently."""
    if not set_gmv:
        return None
    for cand in (row.get("csv_set") or "", row.get("set") or ""):
        stripped = re.sub(r"^[A-Z]{1,5}\d*(?:\.\d+)?\s*:\s*", "", cand).strip()
        if norm(stripped) in set_gmv:
            return set_gmv[norm(stripped)]
    alias = GMV_SET_ALIASES.get(row.get("set") or "")
    if alias and norm(alias) in set_gmv:
        return set_gmv[norm(alias)]
    return None


def admit_50plus(row, set_gmv):
    """Admission test for a new $50+ card."""
    if row["avg"] < MIN_AVG_50PLUS:
        return False
    if set_gmv:
        gmv = gmv_rank_for(row, set_gmv)
        return gmv is not None and gmv <= GMV_HOT_SETS
    return row["rank"] <= 30 or row["avg"] >= 140.0


def admit_cheap(row):
    """Admission test for a new $1-$50 card."""
    return row["rank"] <= CHEAP_BAND_MAX_RANK


# Eligibility gate (Dec 14, 2026). PRICE_FLOOR mirrors the daily
# builder's $5 floor (build-tcg500-snapshots.py): a constituent under
# it never counts, so keeping it on the list just inflates the
# waiting count. Gap-pool placeholders likewise never count.
PRICE_FLOOR = 5.0


def is_gap_pool(entry):
    return str((entry or {}).get("why") or "").strip().upper().startswith("GAP POOL ONLY")


def pick_market_price(card):
    """TCGdex tcgplayer market price, same variant pick order as the
    daily builder (variants_detailed first, then top-level pricing)."""
    by_key = {}
    for v in (card or {}).get("variants_detailed") or []:
        tp = ((v.get("pricing") or {}).get("tcgplayer") or {})
        for key, sub in tp.items():
            if isinstance(sub, dict) and isinstance(sub.get("marketPrice"), (int, float)):
                by_key.setdefault(key, float(sub["marketPrice"]))
    if not by_key:
        tp = ((card or {}).get("pricing") or {}).get("tcgplayer") or {}
        for key, sub in tp.items():
            if isinstance(sub, dict) and isinstance(sub.get("marketPrice"), (int, float)):
                by_key.setdefault(key, float(sub["marketPrice"]))
    for key in ("normal", "holofoil", "reverse-holofoil", "reverseHolofoil",
                "1stEditionHolofoil"):
        if key in by_key:
            return by_key[key]
    return next(iter(by_key.values())) if by_key else None


def eligibility_reason(entry, fresh50_ids, price_info):
    """None if the entry may stay on the list, else the drop reason.
    price_info: {id: (price_or_None, status)} with status
    ok / no-price / fetch-failed / unknown. A fetch failure never
    drops a card; a verified under-floor or missing price does,
    unless fresh $50+ evidence carries a missing price honestly."""
    cid = entry["id"]
    if is_gap_pool(entry) and cid not in fresh50_ids:
        return "gap-pool placeholder, no fresh $50+ evidence"
    price, status = (price_info or {}).get(cid, (None, "unknown"))
    if status == "ok" and price is not None and price < PRICE_FLOOR:
        return "under $%.0f floor (market $%.2f)" % (PRICE_FLOOR, price)
    if status == "no-price" and cid not in fresh50_ids:
        return "no usable market price, no fresh $50+ evidence"
    return None


def build_new_list(current, fresh50, fresh1, month_ym, run_label,
                   set_gmv, set_window, hoshino, price_info=None):
    """fresh50/fresh1: lists of resolved rows ({..., 'rank', 'avg',
    identity fields}). Returns (new_list, stats)."""
    cur_by_id = {c["id"]: c for c in current}
    f50_ids = [r["id"] for r in fresh50]
    f1_ids = [r["id"] for r in fresh1]
    f50_by_id = {r["id"]: r for r in fresh50}
    f1_by_id = {r["id"]: r for r in fresh1}

    def fresh_note(r, band):
        note = "%s: TCGplayer %s copies-sold #%d (%s band), avg $%.2f. Copies-sold rank, not GMV." % (
            run_label, month_label(month_ym), r["rank"], band, r["avg"])
        gmv = gmv_rank_for(r, set_gmv)
        if gmv:
            note += " Set GMV #%d%s." % (gmv, (" (%s)" % set_window) if set_window else "")
        return note

    def hoshino_note(card_id, name):
        for d in (hoshino.get("dearest_raw_nm") or []):
            if norm(d["card"]) == norm(name):
                return " Hoshino %s: dearest %s Raw NM card, median $%s (%s sales)." % (
                    month_label(month_ym), d["set"], d["median"], d["sales"])
        return ""

    def make_entry(r, band):
        note = fresh_note(r, "$50+" if band == "50+" else "$1-$50")
        note += hoshino_note(r["id"], r["name"])
        if not r.get("verified_ptcg"):
            note += " pokemontcg.io id NOT verified (API unreachable or set not carried there); TCGdex id used -- re-verify before relying on the rollback rail."
        if r.get("image_missing"):
            note += " Card art not yet on the TCGdex CDN (HTTP 404 on the API-declared image URL) -- identity verified via TCGdex + pokemontcg.io; art gap recorded, card kept on traded value."
        ev_src = "TCGplayer Seller Blog, Top Selling Pokemon Cards %s (published %s)" % (
            month_label(month_ym), add_month(month_ym))
        if hoshino:
            ev_src += "; Hoshino Pokemon Market Report, %s edition" % short_month_label(add_month(month_ym))
        return {
            "id": r["id"], "name": r["name"], "number": r["number"],
            "set": r["set"], "setId": r["setId"], "rarity": r["rarity"],
            "image": r["image"],
            "evidenceTier": "direct" if band == "50+" else "partial",
            "evidence": note, "evidenceSource": ev_src, "why": note,
            "_band": band, "_csv_rank": r["rank"],
            "_image_missing": bool(r.get("image_missing")),
        }

    # Only ADMITTED fresh cards get entries (see the admission rule
    # above). The rest are considered and rejected -- they stay out
    # of the list, and the report says how many were considered.
    # (Eligibility backfill below may still pull from the rejected
    # fresh rows, in rank order, when ranked entries are dropped.)
    new_entries = {}
    fresh_considered = 0
    for r in fresh50 + fresh1:
        band = "50+" if r in fresh50 else "1-50"
        if r["id"] in cur_by_id:
            continue
        fresh_considered += 1
        admitted = admit_50plus(r, set_gmv) if band == "50+" else admit_cheap(r)
        if not admitted:
            continue
        new_entries[r["id"]] = make_entry(r, band)

    # Block A: carried direct-tier cards that appear in this month's $50+ CSV.
    block_a = [c for c in current
               if c.get("evidenceTier") == "direct" and c["id"] in f50_by_id]
    # Block B: new $50+ cards, CSV rank order.
    block_b = [new_entries[r["id"]] for r in fresh50 if r["id"] in new_entries]
    # Block C: all other carried cards, current relative order.
    a_ids = {c["id"] for c in block_a}
    block_c = [c for c in current if c["id"] not in a_ids]
    # Block D: new $1-$50 cards, CSV rank order.
    block_d = [new_entries[r["id"]] for r in fresh1 if r["id"] in new_entries]

    room_for_c = 100 - len(block_a) - len(block_b) - len(block_d)
    if room_for_c < 0:
        # Pathological: more fresh cards than slots. Drop from the
        # bottom of D first, then B, so the list still fills to 100.
        while room_for_c < 0 and block_d:
            block_d.pop()
            room_for_c += 1
        while room_for_c < 0 and block_b:
            block_b.pop()
            room_for_c += 1
    overflow_c = block_c[room_for_c:]
    block_c = block_c[:room_for_c]

    ordered = block_a + block_b + block_c + block_d
    assert len(ordered) == 100, "ranking produced %d entries, not 100" % len(ordered)

    # Eligibility gate (Dec 14, 2026): drop entries the daily builder
    # can never count (gap-pool without fresh evidence, under the $5
    # floor, no price without fresh $50+ evidence) and backfill the
    # slots -- eligible carried overflow first (continuity), then
    # fresh $50+ rows in copies-rank order, then fresh $1-$50 rows
    # with avg >= $5. Backfill fresh cards need a verified price
    # >= $5; a price fetch failure does not qualify a NEW card.
    f50_id_set = set(f50_by_id)
    eligibility_dropped = []
    kept = []
    for c in ordered:
        reason = eligibility_reason(c, f50_id_set, price_info)
        if reason:
            eligibility_dropped.append({"id": c["id"], "name": c.get("name", ""),
                                        "reason": reason})
        else:
            kept.append(c)
    backfilled_ids = []
    if len(kept) < 100:
        present = {c["id"] for c in kept}
        pool = []
        for c in overflow_c:
            if c["id"] not in present and not eligibility_reason(c, f50_id_set, price_info):
                pool.append(c)
        for rows, band in ((fresh50, "50+"), (fresh1, "1-50")):
            for r in rows:
                if r["id"] in present or r["id"] in cur_by_id:
                    continue
                if band == "1-50" and r["avg"] < PRICE_FLOOR:
                    continue
                price, status = (price_info or {}).get(r["id"], (None, "unknown"))
                if status != "ok" or price is None or price < PRICE_FLOOR:
                    continue
                pool.append(new_entries.get(r["id"]) or make_entry(r, band))
        for c in pool:
            if len(kept) >= 100:
                break
            if c["id"] in {k["id"] for k in kept}:
                continue
            kept.append(c)
            backfilled_ids.append(c["id"])
    if len(kept) != 100:
        raise ValueError(
            "eligibility gate left %d entries (dropped %d, backfilled %d); "
            "refusing to publish a short list" % (
                len(kept), len(eligibility_dropped), len(backfilled_ids)))
    ordered = kept

    out = []
    for i, c in enumerate(ordered, start=1):
        e = dict(c)
        e.pop("_band", None)
        e.pop("_csv_rank", None)
        e.pop("_image_missing", None)
        old = cur_by_id.get(c["id"])
        if old is not None:
            # Carried card: keep existing evidence, append this pass.
            r = f50_by_id.get(c["id"]) or f1_by_id.get(c["id"])
            if is_gap_pool(old) and c["id"] in f50_by_id:
                # Promoted (Dec 14, 2026): fresh $50+ evidence replaces
                # the gap-pool placeholder -- the old why prefix made
                # the daily builder exclude the card forever, even
                # after real evidence arrived.
                add = fresh_note(f50_by_id[c["id"]], "$50+") + hoshino_note(c["id"], c["name"])
                add += " Promoted from gap-pool placeholder on fresh evidence (%s)." % run_label
                e["evidence"] = add
                e["why"] = add
                e["evidenceTier"] = "direct"
                e["evidenceSource"] = ("TCGplayer Seller Blog, Top Selling Pokemon Cards %s "
                                       "(published %s)" % (month_label(month_ym),
                                                           add_month(month_ym)))
            elif r is not None:
                band = "$50+" if c["id"] in f50_by_id else "$1-$50"
                add = fresh_note(r, band) + hoshino_note(c["id"], c["name"])
                e["evidence"] = (old.get("evidence") or "") + " " + add
                e["why"] = (old.get("why") or "") + " " + add
            else:
                add = "%s: carried forward (no fresh TCGplayer signal)." % run_label
                e["evidence"] = (old.get("evidence") or "") + " " + add
                e["why"] = (old.get("why") or "") + " " + add
            for k in ("evidenceTier", "observed90d", "cleanSoldCount90d",
                      "medianPrice", "floorOrCensus"):
                if k in old and not (k == "evidenceTier" and is_gap_pool(old)
                                     and c["id"] in f50_by_id):
                    e[k] = old[k]
        e["rank"] = i
        e["draftRank"] = i
        out.append(e)
    stats = {
        "block_a": len(block_a), "block_b": len(block_b),
        "block_c": len(block_c), "block_d": len(block_d),
        "new_ids": sorted(new_entries.keys()),
        "dropped_ids": sorted(set(cur_by_id) - {c["id"] for c in out}),
        "image_missing_ids": sorted(c["id"] for c in ordered if c.get("_image_missing")),
        "fresh_considered": fresh_considered,
        "fresh_admitted": len(block_b) + len(block_d),
        "gmv_available": bool(set_gmv),
        "eligibility_dropped": eligibility_dropped,
        "backfilled_ids": backfilled_ids,
        "promoted_ids": sorted(c["id"] for c in out
                               if is_gap_pool(cur_by_id.get(c["id"]) or {})
                               and c["id"] in f50_by_id),
    }
    return out, stats


def validate(entries, id_map_additions, price_info=None, fresh50_ids=None):
    errors = []
    if len(entries) != 100:
        errors.append("expected 100 entries, got %d" % len(entries))
    ranks = [e.get("rank") for e in entries]
    if sorted(ranks) != list(range(1, 101)):
        errors.append("ranks are not exactly 1-100")
    ids = [e.get("id") for e in entries]
    if len(set(ids)) != len(ids):
        errors.append("duplicate ids: %s" % sorted({i for i in ids if ids.count(i) > 1}))
    for e in entries:
        for f in REQUIRED_FIELDS:
            if f not in e or e[f] in (None, ""):
                errors.append("entry %s missing field %s" % (e.get("id"), f))
        if e.get("evidenceTier") not in ("direct", "partial"):
            errors.append("entry %s bad tier %r" % (e.get("id"), e.get("evidenceTier")))
    for e in entries:
        if is_gap_pool(e):
            errors.append("entry %s is still a gap-pool placeholder" % e.get("id"))
        reason = eligibility_reason(e, set(fresh50_ids or []), price_info)
        if reason:
            errors.append("entry %s ineligible: %s" % (e.get("id"), reason))
    new_ids = [e["id"] for e in entries if e["id"] not in id_map_additions.get("_carried", set())]
    for nid in new_ids:
        if nid not in id_map_additions:
            errors.append("new card %s has no id-map entry" % nid)
    return errors


def write_report(path, month_ym, run_label, sources, stats, current, new_list,
                 unresolved, hoshino, set_gmv):
    cur_by_id = {c["id"]: c for c in current}
    new_by_id = {c["id"]: c for c in new_list}
    ins = [(c["rank"], c["id"], c["name"], c["set"]) for c in new_list if c["id"] not in cur_by_id]
    outs = [(cur_by_id[i]["rank"], i, cur_by_id[i]["name"], cur_by_id[i]["set"])
            for i in stats["dropped_ids"]]
    moves = []
    for c in new_list:
        old = cur_by_id.get(c["id"])
        if old is not None and abs(old["rank"] - c["rank"]) >= 5:
            moves.append((old["rank"] - c["rank"], old["rank"], c["rank"], c["id"], c["name"]))
    moves.sort(reverse=True)
    lines = []
    lines.append("# Pokemon 100 reconstitution — %s" % month_label(month_ym))
    lines.append("")
    lines.append("Automated monthly reconstitution (GitHub Actions, no agent). "
                 "Run: %s. Covered month: %s." % (run_label, month_label(month_ym)))
    lines.append("")
    lines.append("## Sources")
    for s in sources:
        lines.append("- %s" % s)
    if hoshino:
        lines.append("- Hoshino Pokemon Market Report, %s edition (%s recorded sales, %s venues): %s"
                     % (short_month_label(add_month(month_ym)), hoshino.get("recorded_sales", "?"),
                        hoshino.get("venues", "?"), hoshino.get("url", "")))
    else:
        lines.append("- Hoshino report: UNAVAILABLE this run (best-effort source, skipped).")
    lines.append("- Sets GMV cross-check: %s" % ("used (%d sets ranked)" % len(set_gmv) if set_gmv else "unavailable this run (best-effort source, skipped)"))
    lines.append("")
    lines.append("## Result")
    lines.append("- 100 entries: %d carried direct in $50+ CSV (block A), %d new $50+ (block B), "
                 "%d carried (block C), %d new $1-$50 (block D)."
                 % (stats["block_a"], stats["block_b"], stats["block_c"], stats["block_d"]))
    lines.append("- Cards in: %d. Cards out: %d." % (len(ins), len(outs)))
    lines.append("- Admission rule: %d fresh new cards considered, %d admitted. "
                 "$50+: set in GMV top %d and avg >= $%.0f%s; $1-$50: copies-rank <= %d."
                 % (stats["fresh_considered"], stats["fresh_admitted"], GMV_HOT_SETS,
                    MIN_AVG_50PLUS,
                    "" if stats["gmv_available"] else " (sets GMV was UNAVAILABLE -- fallback: avg >= $%.0f and (rank <= 30 or avg >= $140))" % MIN_AVG_50PLUS,
                    CHEAP_BAND_MAX_RANK))
    lines.append("- Eligibility gate: %d ranked entries dropped as uncountable, %d slots backfilled, %d gap-pool cards promoted on fresh evidence."
                 % (len(stats.get("eligibility_dropped") or []),
                    len(stats.get("backfilled_ids") or []),
                    len(stats.get("promoted_ids") or [])))
    for d in stats.get("eligibility_dropped") or []:
        lines.append("  - dropped %s (%s): %s" % (d["name"], d["id"], d["reason"]))
    lines.append("")
    lines.append("## Cards in (%d)" % len(ins))
    for rank, cid, name, s in sorted(ins):
        lines.append("- #%d %s (%s) — %s" % (rank, name, cid, s))
    lines.append("")
    lines.append("## Cards out (%d)" % len(outs))
    for rank, cid, name, s in sorted(outs):
        lines.append("- was #%d %s (%s) — %s" % (rank, name, cid, s))
    lines.append("")
    lines.append("## Biggest rank moves (carried cards, |delta| >= 5)")
    for delta, old_r, new_r, cid, name in moves[:15]:
        lines.append("- %s: #%d -> #%d (%+d)" % (name, old_r, new_r, delta))
    if not moves:
        lines.append("- None.")
    lines.append("")
    lines.append("## Notes / gaps")
    lines.append("- TCGplayer CSVs carry copies-sold RANK and average price only -- no "
                 "copies counts, so no traded-value dollar figure is computed for new "
                 "cards; new cards carry no observed90d.")
    if unresolved:
        lines.append("- %d CSV rows could not be resolved to a card and were skipped:" % len(unresolved))
        for row, reason in unresolved[:20]:
            lines.append("  - #%d %s (%s): %s" % (row["rank"], row["name"], row["set"], reason))
    else:
        lines.append("- Every CSV row resolved to a card.")
    lines.append("- Carried cards keep their previous evidence (Midpoint proxy / "
                 "PriceCharting census values stay labelled with their original windows).")
    missing = stats.get("image_missing_ids") or []
    if missing:
        lines.append("- Card art not yet on the TCGdex CDN (HTTP 404 on the API-declared "
                     "image URL) for %d of the 100 cards -- identity verified via TCGdex "
                     "+ pokemontcg.io; kept on traded value: %s."
                     % (len(missing), ", ".join(missing)))
    else:
        lines.append("- All 100 image URLs returned HTTP 200.")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description="Monthly Pokemon 100 reconstitution")
    ap.add_argument("--month", default=None,
                    help="Just-ended month YYYY-MM (default: previous calendar month)")
    ap.add_argument("--repo-dir", default=None,
                    help="Repo root (default: parent of this script's tools dir)")
    ap.add_argument("--prev-file", default=None,
                    help="Current constituents file (default: tools/tcg500/tcg500-constituents.json)")
    ap.add_argument("--id-map", default=None,
                    help="Current id-map file (default: tools/tcg500/tcg500-tcgdex-ids.json)")
    ap.add_argument("--dry-run", action="store_true",
                    help="Write outputs to --out-dir only; never touch live files")
    ap.add_argument("--out-dir", default=None, help="Dry-run output directory")
    ap.add_argument("--delay", type=float, default=0.3,
                    help="Seconds between TCGdex/pokemontcg calls")
    args = ap.parse_args(argv)

    month = args.month or prev_month()
    try:
        datetime.date(int(month[:4]), int(month[5:7]), 1)
    except Exception:
        print("ERROR: --month must be YYYY-MM", file=sys.stderr)
        return 2
    run_label = "%s pass" % short_month_label(add_month(month))
    script_dir = os.path.dirname(os.path.abspath(__file__))
    repo = args.repo_dir or os.path.dirname(os.path.dirname(script_dir))
    tools = os.path.join(repo, "tools", "tcg500")
    prev_file = args.prev_file or os.path.join(tools, "tcg500-constituents.json")
    id_map_file = args.id_map or os.path.join(tools, "tcg500-tcgdex-ids.json")
    if args.dry_run and not args.out_dir:
        print("ERROR: --dry-run needs --out-dir", file=sys.stderr)
        return 2
    try:
        current = json.load(open(prev_file, encoding="utf-8"))
        id_doc = json.load(open(id_map_file, encoding="utf-8"))
    except Exception as e:
        print("ERROR: cannot read inputs: %s" % e, file=sys.stderr)
        return 2
    if not isinstance(current, list) or len(current) != 100:
        print("ERROR: prev constituents file must hold exactly 100 entries", file=sys.stderr)
        return 2
    id_map = id_doc.get("ids", {}) if isinstance(id_doc, dict) else {}

    log("Reconstituting Pokemon 100 for %s (run label: %s)" % (month_label(month), run_label))

    # --- 1. TCGplayer cards post + CSVs (hard dependency) ---
    post = find_cards_post(month)
    if not post:
        print("ERROR: TCGplayer top-selling-cards post for %s not found" % month_label(month),
              file=sys.stderr)
        return 3
    log("TCGplayer post: %s" % post)
    data, _ = http_get(post)
    url50, url1 = extract_csv_links(data.decode("utf-8", "replace"))
    if not url50 or not url1:
        print("ERROR: CSV download links not found in TCGplayer post", file=sys.stderr)
        return 3
    try:
        rows50 = download_csv(url50, "50+")
        rows1 = download_csv(url1, "1-50")
    except Exception as e:
        print("ERROR: CSV download/parse failed: %s" % e, file=sys.stderr)
        return 3
    log("CSVs: %d rows ($50+), %d rows ($1-$50)" % (len(rows50), len(rows1)))
    if len(rows50) < MIN_CSV_ROWS_PER_BAND or len(rows1) < MIN_CSV_ROWS_PER_BAND:
        print("ERROR: CSVs too short (%d / %d rows); refusing to build from partial data"
              % (len(rows50), len(rows1)), file=sys.stderr)
        return 3

    # --- 2. Sets GMV + Hoshino (best effort) ---
    set_gmv, set_window = fetch_sets_report(month)
    hoshino = fetch_hoshino(add_month(month))

    # --- 3. Resolve every CSV row via TCGdex ---
    tdx = TCGdex(delay=args.delay)
    resolver = Resolver(tdx, id_map, {c["id"] for c in current}, delay=args.delay)
    fresh50, fresh1 = [], []
    seen = set()
    t0 = time.time()
    for n, row in enumerate(rows50 + rows1, start=1):
        r = resolver.resolve_row(row)
        if n % 25 == 0:
            log("  resolved %d/%d rows in %.0fs (fresh: %d $50+, %d $1-$50; %d unresolved)"
                % (n, len(rows50) + len(rows1), time.time() - t0,
                   len(fresh50), len(fresh1), len(resolver.unresolved)))
        if r is None:
            continue
        if r["id"] in seen:
            warn("duplicate resolved id %s (%s); keeping first" % (r["id"], r["name"]))
            continue
        seen.add(r["id"])
        r["rank"] = row["rank"]
        r["avg"] = row["avg"]
        (fresh50 if row["band"] == "50+" else fresh1).append(r)
    log("Resolved: %d ($50+), %d ($1-$50); %d rows unresolved"
        % (len(fresh50), len(fresh1), len(resolver.unresolved)))
    if len(fresh50) + len(fresh1) < MIN_RESOLVED_TOTAL:
        print("ERROR: only %d CSV rows resolved (need >= %d); refusing to build"
              % (len(fresh50) + len(fresh1), MIN_RESOLVED_TOTAL), file=sys.stderr)
        return 3
    top_fail = [u for u in resolver.unresolved if u[0]["rank"] <= 25]
    if top_fail:
        print("ERROR: %d top-25 CSV rows failed resolution; refusing to build" % len(top_fail),
              file=sys.stderr)
        for row, reason in top_fail:
            print("  #%d %s (%s): %s" % (row["rank"], row["name"], row["set"], reason),
                  file=sys.stderr)
        # Print ALL unresolved rows too (the top-25 gate is the
        # failure, but the other reasons are diagnostic evidence).
        other = [u for u in resolver.unresolved if u[0]["rank"] > 25]
        if other:
            print("  (%d more unresolved rows:)" % len(other), file=sys.stderr)
            for row, reason in other:
                print("  #%d %s (%s): %s" % (row["rank"], row["name"], row["set"], reason),
                      file=sys.stderr)
        return 3

    # --- 3b. Current market prices for the eligibility gate ---
    # Every current + fresh card, via its TCGdex id. A transport
    # failure marks the card fetch-failed (kept if carried, never
    # qualifies as a new backfill); mass failure aborts the run.
    price_info = {}
    tdx_by_card = {}
    for c in current:
        if id_map.get(c["id"]):
            tdx_by_card[c["id"]] = id_map[c["id"]]
    for r in fresh50 + fresh1:
        tdx_by_card[r["id"]] = r["tdx_id"]
    fetch_failed = 0
    for cid, tdx_id in sorted(tdx_by_card.items()):
        card = None
        for _attempt in range(2):
            try:
                card = tdx.card(tdx_id)
                break
            except Exception:
                time.sleep(3)
        if card is None:
            price_info[cid] = (None, "fetch-failed")
            fetch_failed += 1
            continue
        price = pick_market_price(card)
        price_info[cid] = (price, "ok") if price is not None else (None, "no-price")
    log("Prices: %d checked, %d no-price, %d fetch-failed" % (
        len(price_info),
        sum(1 for v in price_info.values() if v[1] == "no-price"),
        fetch_failed))
    if tdx_by_card and fetch_failed > len(tdx_by_card) // 4:
        print("ERROR: %d/%d price fetches failed; refusing to gate on a broken price rail"
              % (fetch_failed, len(tdx_by_card)), file=sys.stderr)
        return 3

    # --- 4. Rank ---
    sources = [
        "TCGplayer Seller Blog, Top Selling Pokemon Cards on TCGplayer: %s: %s"
        % (month_label(month), post),
        "TCGplayer CSVs: PKMN Top Selling Singles $50+ and $1-$50, %s (copies sold %s)"
        % (month_label(month),
           "window stated on the post"),
    ]
    try:
        new_list, stats = build_new_list(current, fresh50, fresh1, month, run_label,
                                         set_gmv, set_window, hoshino,
                                         price_info=price_info)
    except ValueError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 3

    # --- 5. Id-map additions ---
    carried_ids = {c["id"] for c in current}
    additions = {}
    for e in new_list:
        if e["id"] not in carried_ids:
            additions[e["id"]] = None
    # resolve the tdx id for each new card from the fresh rows
    tdx_by_id = {r["id"]: r["tdx_id"] for r in fresh50 + fresh1}
    new_map = dict(id_map)
    new_methods = dict(id_doc.get("methods", {})) if isinstance(id_doc, dict) else {}
    for nid in additions:
        tdx_id = tdx_by_id.get(nid)
        if not tdx_id:
            print("ERROR: new card %s has no TCGdex id; refusing to build" % nid,
                  file=sys.stderr)
            return 1
        new_map[nid] = tdx_id
        new_methods[nid] = "tcgdex"
    id_doc_out = dict(id_doc) if isinstance(id_doc, dict) else {}
    id_doc_out["ids"] = new_map
    id_doc_out["methods"] = new_methods
    id_doc_out["generated"] = datetime.date.today().isoformat()
    id_doc_out["source"] = "tcgdex"

    # --- 6. Validate BEFORE writing anything ---
    check_map = dict(new_map)
    check_map["_carried"] = carried_ids
    errors = validate(new_list, check_map, price_info=price_info,
                      fresh50_ids={r["id"] for r in fresh50})
    if errors:
        print("ERROR: validation failed:", file=sys.stderr)
        for e in errors:
            print("  - %s" % e, file=sys.stderr)
        return 1

    # --- 7. Write ---
    report_name = "reconstitution-%s.md" % month
    if args.dry_run:
        os.makedirs(args.out_dir, exist_ok=True)
        cons_path = os.path.join(args.out_dir, "tcg500-constituents.json")
        map_path = os.path.join(args.out_dir, "tcg500-tcgdex-ids.json")
        rep_path = os.path.join(args.out_dir, report_name)
    else:
        cons_path = os.path.join(tools, "tcg500-constituents.json")
        map_path = os.path.join(tools, "tcg500-tcgdex-ids.json")
        rep_path = os.path.join(tools, report_name)
    ordered_entries = []
    for e in new_list:
        oe = {}
        for k in ["rank", "draftRank", "id", "name", "number", "set", "setId",
                  "rarity", "image", "evidenceTier", "evidence",
                  "evidenceSource", "observed90d", "cleanSoldCount90d",
                  "medianPrice", "floorOrCensus", "why"]:
            if k in e:
                oe[k] = e[k]
        ordered_entries.append(oe)
    with open(cons_path, "w", encoding="utf-8") as f:
        json.dump(ordered_entries, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with open(map_path, "w", encoding="utf-8") as f:
        json.dump(id_doc_out, f, indent=1, sort_keys=True, ensure_ascii=False)
        f.write("\n")
    write_report(rep_path, month, run_label, sources, stats, current, new_list,
                 resolver.unresolved, hoshino, set_gmv)
    log("Wrote %s" % cons_path)
    log("Wrote %s (%d id-map entries, +%d new)"
        % (map_path, len(new_map), len(additions)))
    log("Wrote %s" % rep_path)
    log("In: %d  Out: %d  (blocks A=%d B=%d C=%d D=%d; fresh considered %d, admitted %d)"
        % (len([c for c in new_list if c["id"] not in carried_ids]),
           len(stats["dropped_ids"]),
           stats["block_a"], stats["block_b"], stats["block_c"], stats["block_d"],
           stats["fresh_considered"], stats["fresh_admitted"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
