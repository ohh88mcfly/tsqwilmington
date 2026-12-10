#!/usr/bin/env python3
"""Monthly venue watch for the Trolley Square guide. Three jobs, one summary.

  1. ACTIVE VENUE RE-CHECK. For every venue whose status is 'open', fetch its
     statusSource (the page the guide already treats as the verification source --
     usually Instagram) and look for closure / relocation signals.

     CONSERVATIVE BY POLICY. Wrongly marking a live restaurant closed is the worst
     outcome this tool can produce, so it is biased hard the other way: a venue is
     only ever reported closed on a CLEAR signal. On any fetch failure, bot wall,
     login wall, thin/login-walled page, or ambiguity the status is LEFT UNCHANGED
     and the venue is reported as 'could not verify'. venues.json is NOT written
     unless --write is passed.

  2. NEW VENUE SEARCH. Ask OpenStreetMap (Overpass API) for
     amenity=restaurant|bar|cafe|fast_food|pub inside the geofence drawn in
     tools/target-area.json, and list anything the guide does not already carry.
     Matching is name-normalised (case, accents, punctuation, apostrophes, '&' vs
     'and', generic suffixes) AND proximity-aware, so a venue the guide covers is
     not re-reported as 'new' just because OSM spells it differently.

  3. THE SUMMARY. One plain-text report of at most ~3000 characters, sized for a
     Telegram message. It ALWAYS prints, even when there is nothing to report --
     an empty run still produces the header and an explicit 'nothing found' line.

Foursquare is a quarterly bulk release and is deliberately NOT touched here.

Conventions reused from the house tooling: the Overpass multi-endpoint fallback
from tools/pull-osm-tags.py, the name normaliser and ray-cast polygon test from
tools/measure-fsq.py, scratch under /opt/data/profiles/webdev/cache/scratch, and
venues.json written at indent=1 like tools/build-venues.py. No DuckDB needed.

USAGE
    python3 tools/monthly-venue-check.py              # report only (default)
    python3 tools/monthly-venue-check.py --write      # apply clear closures
    python3 tools/monthly-venue-check.py --no-network  # offline; still prints
    python3 tools/monthly-venue-check.py --out tools/monthly-report.json
"""

import argparse
import datetime as dt
import glob
import gzip
import json
import math
import os
import pathlib
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRATCH = pathlib.Path("/opt/data/profiles/webdev/cache/scratch")
AREA = ROOT / "tools/target-area.json"
VENUES = ROOT / "venues.json"

UA = "tsqwilmington-monthly-watch/1.0 (+https://ohh88mcfly.github.io/tsqwilmington/)"
# Same fallback ladder as tools/pull-osm-tags.py: the public endpoints throttle and
# the primary one is regularly at capacity (502), so try each in turn.
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# --------------------------------------------------------------------------- #
# real-browser fallback
# --------------------------------------------------------------------------- #
# Some statusSource hosts (delawareonline.com, doordash.com, yelp.com, ...) answer a
# plain HTTP client with 402/403: the block is bot detection, not a login wall. A real
# browser that runs the page's JavaScript gets past most of it. So when the plain fetch
# is blocked, the script re-tries that venue in the packaged Chromium (the same binary
# tools/build-icons.py rasterises with), driven over CDP. It is a FALLBACK only -- a
# normal run with no blocks never launches a browser -- and it is bounded: a per-run
# cap on venues and a wall-clock budget, so a slow or hostile page cannot push the whole
# job past its 15-minute cron ceiling. Instagram's login wall is NOT attempted here (the
# guide's owner has chosen not to log in); those venues stay 'could not verify'.
BROWSER_CANDIDATES = ["/opt/hermes/tools/chromium-1254/chrome-linux64/chrome"]
BROWSER_CANDIDATES += sorted(glob.glob("/opt/hermes/tools/chromium-*/chrome-linux64/chrome"))
# A normal desktop UA: the site's bot rules key on the client, and the harness's default
# headless UA is one of the tells. Paired with --disable-blink-features=AutomationControlled
# (which flips navigator.webdriver back to false) this is what unblocks DoorDash's
# Cloudflare interstitial, which the bare headless browser loops on forever.
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")
BROWSER_MAX_VENUES = 8      # at most this many blocked venues re-tried in one run
BROWSER_BUDGET_S = 300      # wall-clock ceiling for the whole browser phase (~5 min)
BROWSER_FIRST_WAIT_S = 8.0  # settle time before reading a page
BROWSER_RELOAD_WAIT_S = 12.0  # extra settle after a reload when the first read looks walled
# hosts whose statusSource is a login wall we deliberately do NOT cross
LOGIN_WALL_HOSTS = ("instagram.com",)

# amenity values worth watching, and how a hit is labelled in the report.
AMENITY_LABELS = {
    "restaurant": "restaurant", "bar": "bar", "cafe": "cafe",
    "fast_food": "fast_food", "pub": "bar",
}
AMENITY_RE = "^(restaurant|bar|cafe|fast_food|pub)$"

# CLEAR closure phrases. Deliberately narrow: 'is closed' or 'closed Monday' must
# NOT appear here, or every venue with a Tuesday closure gets flagged.
CLOSURE_SIGNALS = [
    "permanently closed", "permanently shut", "has closed", "have closed",
    "we have closed", "we've closed", "now closed", "closed its doors",
    "closing its doors", "closed permanently", "no longer open",
    "no longer in business", "out of business", "gone out of business",
    "under contract to be sold", "shut its doors",
]
# Relocation is 'needs attention', not a closure. Never auto-applied by --write.
RELOCATION_SIGNALS = [
    "relocating", "we have moved", "we've moved", "we are moving",
    "is moving to", "moving to a new", "our new address", "new location",
    "has moved to", "now at ",
]
# Strong bot / challenge walls. A page carrying one is unverifiable, not closed.
# NB: bare 'captcha' is deliberately NOT here -- a live site with a reCAPTCHA form
# prints 'protected by reCAPTCHA' in plain view (Crow Bar's footer does), so matching
# that word condemns perfectly good pages. Only the challenge phrasing counts.
WALL_SIGNALS = [
    "enable javascript", "please enable javascript", "just a moment",
    "checking your browser", "verify you are human", "are you a robot",
    "cf-browser-verification", "complete the captcha", "solve the captcha",
    "request blocked", "you have been blocked",
    "access to this page has been denied", "attention required", "unusual traffic",
    # real-browser challenge interstitials (Cloudflare "Just a moment", Yelp's slide-to-
    # verify). The browser path sees these as ordinary text, so they must read as walls.
    "performing security verification", "security verification",
    "slide right to secure", "make sure you are not a robot", "not a robot",
]
SUMMARY_LIMIT = 2950  # keep the Telegram message under ~3000 chars


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def fetch(url, timeout=25, max_bytes=600_000):
    """Return (status, text) or raise. Transparent gzip, browser-ish UA."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(max_bytes)
        if r.headers.get("Content-Encoding") == "gzip":
            try:
                raw = gzip.decompress(raw)
            except Exception:  # noqa: BLE001 - truncated gzip: use what we have
                pass
        return r.status, raw.decode("utf-8", "replace")


def strip_html(text):
    """Visible-ish text: drop script/style, tags, and collapse whitespace.

    The script/style strip also removes a script left UNCLOSED by a truncated read
    (fetch caps at 600 KB): large app-shell pages end mid-<script>, and a lazy
    </script> match then never fires, leaking the page's JSON i18n dictionary into
    the 'visible' text -- which carries phrases like 'new location' and falsely
    trips the relocation signals."""
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?(?:</\1\s*>|$)", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = text.replace("&amp;", "&").replace("&nbsp;", " ").replace("&#39;", "'")
    return re.sub(r"\s+", " ", text).strip()


def meta_content(text, names):
    """Pull the content of the first matching <meta property|name=...>."""
    for key in names:
        m = re.search(
            r'<meta[^>]+(?:property|name)=["\']' + re.escape(key) + r'["\'][^>]*?'
            r'content=["\']([^"\']*)["\']', text, re.I | re.S)
        if not m:
            m = re.search(
                r'<meta[^>]+content=["\']([^"\']*)["\'][^>]*?'
                r'(?:property|name)=["\']' + re.escape(key) + r'["\']', text, re.I | re.S)
        if m:
            return m.group(1)
    return ""


def norm(s):
    """Name normaliser: case, accents, punctuation, apostrophes, '&' vs 'and', and
    generic trade suffixes. Reused from tools/measure-fsq.py."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.casefold().replace("&", " and ")
    s = re.sub(r"[’'`]", "", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(the|of|inc|llc|co|restaurant|bar|cafe|grill|kitchen|house|"
               r"saloon|tavern|pub|diner|lounge)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def dist_m(lat1, lon1, lat2, lon2):
    return math.hypot((lat1 - lat2) * 111320 * math.cos(math.radians(lat1)),
                      (lon1 - lon2) * 110540)


def in_poly(lat, lon, poly):
    """Ray casting; drops Overpass bbox overshoot outside the drawn shape."""
    if lat is None or lon is None:
        return False
    hit = False
    for i in range(len(poly)):
        y1, x1 = poly[i]
        y2, x2 = poly[(i + 1) % len(poly)]
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


# --------------------------------------------------------------------------- #
# job 1: re-check open venues via statusSource
# --------------------------------------------------------------------------- #
def classify_page(url, status, raw, err):
    """Return (verdict, reason). verdict in {'closed','relocated','ok','unverified'}."""
    if err:
        kind = type(err).__name__
        if isinstance(err, urllib.error.HTTPError):
            code = err.code
            if code in (403, 429):
                return "unverified", f"blocked (HTTP {code})"
            if code == 404:
                return "unverified", "source page gone (HTTP 404)"
            return "unverified", f"HTTP {code}"
        return "unverified", f"fetch failed ({kind})"

    if status in (403, 429):
        return "unverified", f"blocked (HTTP {status})"
    text = raw or ""
    host = urllib.parse.urlparse(url).hostname or ""

    # 1) Instagram (and similar) serve anonymous fetches a login-wall shell. Any
    #    closure wording that leaks into the meta tags is still trustworthy.
    if "instagram.com" in host:
        meta = (meta_content(text, ["og:description", "description", "og:title"]) or "").casefold()
        for sig in CLOSURE_SIGNALS:
            if sig in meta:
                return "closed", f"Instagram text: '{sig}'"
        for sig in RELOCATION_SIGNALS:
            if sig in meta:
                return "relocated", f"Instagram text: '{sig}'"
        return "unverified", "Instagram shows a login wall to anonymous fetches"

    visible = strip_html(text)
    vl = visible.casefold()

    # 2) explicit bot / challenge walls. Tested on VISIBLE text only: a page that
    #    merely embeds a reCAPTCHA script, or names 'captcha' in its JS, is a normal
    #    page, not a wall -- matching the raw HTML wrongly condemned live venues.
    for sig in WALL_SIGNALS:
        if sig in vl:
            return "unverified", f"bot/challenge wall ('{sig}')"

    # 3) too thin to judge -> do not guess
    if len(visible) < 120:
        return "unverified", f"page too thin to judge ({len(visible)} chars)"

    # 4) closure / relocation wording, in visible text or meta tags
    meta = meta_content(text, ["og:description", "description", "og:title"]).casefold()
    pool = f"{vl} || {meta}"
    for sig in CLOSURE_SIGNALS:
        if sig in pool:
            return "closed", f"page says '{sig}'"
    for sig in RELOCATION_SIGNALS:
        if sig in pool:
            return "relocated", f"page says '{sig}'"
    return "ok", "page reachable, no closure signal"


def recheck_venues(venues, offline=False):
    """Plain-HTTP pass. Fills `results` only; findings are collected afterwards so the
    browser fallback (which can flip a verdict) is reflected in them too."""
    results = {}
    for v in venues:
        if v.get("status") != "open":
            continue
        url = v.get("statusSource")
        if not url:
            results[v["id"]] = ("unverified", "no statusSource to check")
            continue
        if offline:
            results[v["id"]] = ("unverified", "network disabled (--no-network)")
            continue
        status = raw = None
        err = None
        try:
            status, raw = fetch(url)
        except Exception as e:  # noqa: BLE001 - classify, never crash
            err = e
        verdict, reason = classify_page(url, status, raw, err)
        results[v["id"]] = (verdict, reason)
        time.sleep(1.5)  # be polite: hammering venues in a burst earns 403/429 walls
    return results


def collect_findings(venues, results):
    """CLEAR closures / relocations across every venue, from the final verdicts."""
    findings = []
    for v in venues:
        if v.get("status") != "open":
            continue
        verdict, reason = results.get(v["id"], ("unverified", "not checked"))
        if verdict in ("closed", "relocated"):
            findings.append({"id": v["id"], "name": v["name"], "url": v.get("statusSource"),
                             "verdict": verdict, "reason": reason})
    return findings


# --------------------------------------------------------------------------- #
# job 1b: real-browser fallback for blocked statusSource pages
# --------------------------------------------------------------------------- #
def _browser_bin():
    """The packaged Chromium, or None when it is not installed."""
    for p in BROWSER_CANDIDATES:
        if os.path.exists(p):
            return p
    return None


def _rmtree_retry(path, tries=3):
    """Remove a profile dir, retrying briefly: Chromium releases the last handle a
    moment after it is signalled, so a single rmtree can leave an empty dir behind."""
    import shutil
    for _ in range(tries):
        shutil.rmtree(path, ignore_errors=True)
        if not os.path.exists(path):
            return
        time.sleep(0.3)


def _browser_available():
    """(True, "") when a browser + websocket client are usable, else (False, why)."""
    if _browser_bin() is None:
        return False, "no Chromium binary found"
    try:
        import websockets.sync.client  # noqa: F401
    except Exception:  # noqa: BLE001
        return False, "websockets library not importable"
    return True, ""


class BrowserSession:
    """One headless Chromium, driven over CDP, reading a URL's visible text.

    Launch flags mirror browser/launcher.py (the packaged browser browser_exec drives):
    --remote-debugging-port=0 with the port read back from DevToolsActivePort (no port
    race), headless, sandbox bypassed (root/Docker). Added here: a desktop UA and
    --disable-blink-features=AutomationControlled -- the two things that turn a bot
    challenge from a permanent loop into a page that loads."""

    def __init__(self, profile_dir):
        self.profile_dir = str(profile_dir)
        self.proc = None
        self.ws = None
        self._mid = 0

    def __enter__(self):
        _rmtree_retry(self.profile_dir)
        os.makedirs(self.profile_dir, mode=0o700, exist_ok=True)
        argv = [
            _browser_bin(), "--remote-debugging-port=0", f"--user-data-dir={self.profile_dir}",
            "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
            "--disable-component-update", "--disable-default-apps", "--disable-sync",
            "--disable-features=Translate", "--password-store=basic", "--headless=new",
            "--no-sandbox", "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled", f"--user-agent={BROWSER_UA}",
            "about:blank",
        ]
        log = open(os.path.join(self.profile_dir, "chromium.log"), "wb")
        self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                     start_new_session=True)
        port = self._wait_for_port()
        ws_url = self._ws_url(port)
        from websockets.sync.client import connect
        self.ws = connect(ws_url, max_size=None, open_timeout=30).__enter__()
        return self

    def _wait_for_port(self, deadline_s=60.0):
        path = os.path.join(self.profile_dir, "DevToolsActivePort")
        end = time.time() + deadline_s
        while time.time() < end:
            if os.path.exists(path):
                try:
                    lines = open(path, encoding="utf-8-sig").read().splitlines()
                    if len(lines) >= 2 and lines[0].isdigit():
                        return int(lines[0])
                except OSError:
                    pass
            if self.proc.poll() is not None:
                raise RuntimeError(f"Chromium exited during startup (code {self.proc.returncode})")
            time.sleep(0.1)
        raise RuntimeError("Chromium did not expose a DevTools port in time")

    def _ws_url(self, port):
        req = urllib.request.Request(f"http://127.0.0.1:{port}/json/version")
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)["webSocketDebuggerUrl"]

    def _call(self, method, params=None, session=None, timeout=60):
        self._mid += 1
        msg = {"id": self._mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        want = self._mid
        while True:
            m = json.loads(self.ws.recv(timeout=timeout))
            if m.get("id") == want:
                if "error" in m:
                    raise RuntimeError(f"{method}: {m['error'].get('message', m['error'])}")
                return m.get("result", {})

    def _extract(self, session):
        expr = ("JSON.stringify({t:(document.body?document.body.innerText:''),"
                "u:location.href,d:document.title})")
        val = self._call("Runtime.evaluate", {"expression": expr, "returnByValue": True},
                         session=session).get("result", {}).get("value", "{}")
        try:
            d = json.loads(val)
        except Exception:  # noqa: BLE001
            d = {}
        return d.get("u", ""), d.get("d", ""), d.get("t", "")

    def read(self, url, first_wait=BROWSER_FIRST_WAIT_S, reload_wait=BROWSER_RELOAD_WAIT_S):
        """Return (final_url, title, visible_text). Reloads once if the first read is a
        challenge/blank page -- Cloudflare interstitials often clear on the second load."""
        tid = self._call("Target.createTarget", {"url": "about:blank"})["targetId"]
        try:
            sid = self._call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
            self._call("Page.enable", session=sid)
            self._call("Runtime.enable", session=sid)
            self._call("Page.navigate", {"url": url}, session=sid)
            time.sleep(first_wait)
            furl, title, text = self._extract(sid)
            if reload_wait and _looks_walled(title, text):
                try:
                    self._call("Page.reload", session=sid)
                    time.sleep(reload_wait)
                    u2, d2, t2 = self._extract(sid)
                    if len(t2) > len(text):
                        furl, title, text = u2, d2, t2
                except Exception:  # noqa: BLE001 - a reload failure keeps the first read
                    pass
            return furl, title, text
        finally:
            try:
                self._call("Target.closeTarget", {"targetId": tid})
            except Exception:  # noqa: BLE001
                pass

    def __exit__(self, *exc):
        try:
            if self.ws is not None:
                self.ws.close()
        except Exception:  # noqa: BLE001
            pass
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        return False


def _looks_walled(title, text):
    """A challenge/blank page: a wall signal in the visible text, or too thin to judge."""
    vl = (text or "").casefold()
    if any(sig in vl for sig in WALL_SIGNALS):
        return True
    return len((text or "").strip()) < 120


def _classify_browser(url, title, text):
    """Classify a browser-read page with the SAME conservative rules as the HTTP path."""
    blob = f"{title}\n{text}".casefold()
    if "page not found" in blob:
        return "unverified", "source page gone (browser: 404)"
    verdict, reason = classify_page(url, 200, text, None)
    # A challenge page whose body renders no text (Yelp's CAPTCHA lives in a frame) reads
    # as "too thin"; its title is a bare hostname. Name it for what it is, not a guess.
    if (verdict == "unverified" and "too thin" in reason
            and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", (title or "").strip().casefold())):
        return "unverified", "browser hit a challenge wall (no readable page text)"
    return verdict, reason


def _blocked_reason(reason):
    """A plain-fetch reason that a real browser might get past (a block, not a login wall)."""
    r = reason or ""
    return (r.startswith("blocked (HTTP") or r.startswith("HTTP ")
            or r.startswith("fetch failed") or "bot/challenge wall" in r)


def browser_recheck(venues, results, budget_s=BROWSER_BUDGET_S, max_venues=BROWSER_MAX_VENUES):
    """Re-try blocked venues in a real browser. Mutates `results` in place.

    Returns (attempted, read, capped, note): `read` counts venues whose page was actually
    read (verdict 'ok'); `capped` is True when a venue/budget cap stopped the phase early;
    `note` is a short human string for the summary, or None."""
    ok, why = _browser_available()
    if not ok:
        return 0, 0, False, f"browser fallback unavailable ({why})"

    candidates = []
    for v in venues:
        if v.get("status") != "open":
            continue
        url = v.get("statusSource")
        if not url:
            continue
        host = urllib.parse.urlparse(url).hostname or ""
        if any(h in host for h in LOGIN_WALL_HOSTS):  # Instagram: never crossed by choice
            continue
        verdict, reason = results.get(v["id"], ("unverified", ""))
        if verdict == "unverified" and _blocked_reason(reason):
            candidates.append(v)
    if not candidates:
        return 0, 0, False, None

    attempted = read = 0
    capped = False
    note = None
    profile = SCRATCH / "venue-browser-profile"
    started = time.time()
    try:
        with BrowserSession(profile) as bs:
            for v in candidates:
                if attempted >= max_venues or (time.time() - started) > budget_s:
                    capped = True
                    break
                attempted += 1
                try:
                    furl, title, text = bs.read(v["statusSource"])
                except Exception as e:  # noqa: BLE001 - never crash the run
                    results[v["id"]] = ("unverified", f"browser fetch failed ({type(e).__name__})")
                    continue
                verdict, reason = _classify_browser(v["statusSource"], title, text)
                results[v["id"]] = (verdict, reason)
                if verdict == "ok":
                    read += 1
                print(f"  · browser {v['name']}: {verdict} — {reason}", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 - a launch/connection failure leaves the rest unverified
        note = f"browser fallback failed ({type(e).__name__}); remaining venues left unverified"
    else:
        note = f"browser fallback re-tried {attempted} blocked venue(s), read {read}"
        if capped:
            note += f"; capped at {max_venues} venues / {budget_s}s"
    finally:
        _rmtree_retry(profile)
    return attempted, read, capped, note


# --------------------------------------------------------------------------- #
# job 2: new venues inside the geofence via Overpass
# --------------------------------------------------------------------------- #
def overpass(query, offline=False):
    """Try each endpoint in turn. Returns (elements, host) or (None, None)."""
    if offline:
        return None, None
    data = urllib.parse.urlencode({"data": query}).encode()
    last = None
    for host in ENDPOINTS:
        for attempt in (1, 2):  # one retry per host: the public ones 502 under load
            try:
                req = urllib.request.Request(host, data=data,
                                             headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=90) as r:
                    return json.load(r).get("elements", []), host
            except Exception as e:  # noqa: BLE001
                last = f"{host} -> {type(e).__name__}: {str(e)[:80]}"
                print(f"  ! {last}", file=sys.stderr)
        print(f"  ! trying next Overpass mirror", file=sys.stderr)
    print(f"  ! all Overpass endpoints failed; last: {last}", file=sys.stderr)
    return None, None


def known_closed_norms():
    """Normalised names the guide has already recorded as closed (tools/venue-audit.json).
    OSM keeps stale POIs for shut venues; suppressing these stops the monthly message
    from repeatedly re-proposing a venue we knowingly removed."""
    out = set()
    audit = ROOT / "tools/venue-audit.json"
    if audit.exists():
        try:
            for v in json.loads(audit.read_text()).get("venues", []):
                if v.get("status") == "closed" and v.get("name"):
                    out.add(norm(v["name"]))
        except Exception:  # noqa: BLE001 - a malformed audit must not break the run
            pass
    return out


def find_new_venues(venues, poly, offline=False):
    q = (f'[out:json][timeout:90];\n(\n'
         f'  node[amenity~"{AMENITY_RE}"](poly:"{poly_spec(poly)}");\n'
         f'  way[amenity~"{AMENITY_RE}"](poly:"{poly_spec(poly)}");\n'
         f'  relation[amenity~"{AMENITY_RE}"](poly:"{poly_spec(poly)}");\n'
         f');\nout center tags;')
    els, host = overpass(q, offline=offline)
    if els is None:
        return None, None  # signal: OSM unavailable this run

    known_norm = {norm(v["name"]): v for v in venues}
    closed_norm = known_closed_norms()
    known_pts = [(v["lat"], v["lon"]) for v in venues
                 if isinstance(v.get("lat"), (int, float)) and isinstance(v.get("lon"), (int, float))]

    def covered(name, lat, lon):
        nm = norm(name)
        if not nm:
            return True
        for kn in known_norm:
            if not kn:
                continue
            if nm == kn:
                return True
            if (nm.startswith(kn) or kn.startswith(nm)) and abs(len(nm) - len(kn)) <= 6:
                return True
        # proximity backstop: an OSM place sitting on a known venue is covered even
        # if its name is spelled differently (a chain trading under another name).
        if lat is not None and lon is not None:
            for kla, klo in known_pts:
                if dist_m(lat, lon, kla, klo) <= 60:
                    return True
        return False

    seen, new, suppressed = set(), [], 0
    for e in els:
        tags = e.get("tags", {})
        name = tags.get("name") or tags.get("brand")
        amenity = tags.get("amenity", "")
        lat = e.get("lat") or (e.get("center") or {}).get("lat")
        lon = e.get("lon") or (e.get("center") or {}).get("lon")
        if not name or not in_poly(lat, lon, poly):
            continue
        key = norm(name)
        if key in seen:
            continue
        seen.add(key)
        if covered(name, lat, lon):
            continue
        if key in closed_norm:            # already recorded closed: not 'new'
            suppressed += 1
            continue
        new.append({"name": name, "amenity": amenity,
                    "label": AMENITY_LABELS.get(amenity, amenity),
                    "lat": lat, "lon": lon,
                    "cuisine": tags.get("cuisine"),
                    "website": tags.get("website") or tags.get("contact:website"),
                    "osm": f'{e["type"]}/{e["id"]}'})
    new.sort(key=lambda r: r["name"].casefold())
    return new, suppressed


def poly_spec(poly):
    """Overpass poly: 'lat1 lon1 lat2 lon2 ...' from [[lat,lon], ...]."""
    return " ".join(f"{la:.6f} {lo:.6f}" for la, lo in poly)


# --------------------------------------------------------------------------- #
# summary
# --------------------------------------------------------------------------- #
def build_summary(date, findings, new_venues, results, venues, suppressed=0, browser_note=None):
    open_ids = [v["id"] for v in venues if v.get("status") == "open"]
    lines = [f"Trolley Square venue watch — {date}", ""]

    # CLOSED / NEEDS ATTENTION
    lines.append(f"CLOSED / NEEDS ATTENTION ({len(findings)})")
    if findings:
        for f in findings:
            tag = "CLOSED" if f["verdict"] == "closed" else "MOVED?"
            lines.append(f"  • {f['name']} [{tag}] — {f['reason']}")
            lines.append(f"    {f['url']}")
    else:
        lines.append("No closures detected.")
    lines.append("")

    # POSSIBLE NEW VENUES
    if new_venues is None:
        lines.append("POSSIBLE NEW VENUES")
        lines.append("  OSM unreachable this run — skipped.")
    else:
        lines.append(f"POSSIBLE NEW VENUES ({len(new_venues)})")
        if new_venues:
            for n in new_venues:
                extra = f" — {n['website']}" if n.get("website") else ""
                lines.append(f"  • {n['name']} ({n['label']}) not in guide{extra}")
        else:
            lines.append("No new venues found.")
        if suppressed:
            lines.append(f"  ({suppressed} OSM hit(s) suppressed: already recorded closed)")
    lines.append("")

    # COULD NOT VERIFY — grouped by reason to stay inside the char budget
    groups = {}
    for vid in open_ids:
        verdict, reason = results.get(vid, ("unverified", "not checked"))
        if verdict in ("closed", "relocated", "ok"):
            continue
        name = next((v["name"] for v in venues if v["id"] == vid), vid)
        groups.setdefault(reason, []).append(name)
    total_cv = sum(len(x) for x in groups.values())
    verified = sum(1 for vid in open_ids if results.get(vid, ("", ""))[0] == "ok")
    lines.append(f"COULD NOT VERIFY ({total_cv} — status left unchanged, no action)")
    if not groups:
        lines.append(f"All {len(open_ids)} open venues re-verified or actioned above.")
    else:
        for reason, names in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            shown = ", ".join(names[:8])
            more = f" (+{len(names) - 8})" if len(names) > 8 else ""
            lines.append(f"  • {reason}: {shown}{more}")
    if browser_note:
        lines.append(f"  ({browser_note})")
    lines.append("")
    lines.append(f"open venues: {len(open_ids)} · re-verified: {verified} · "
                 f"flagged: {len(findings)} · unverified: {total_cv}")
    return "\n".join(lines).rstrip() + "\n"


def trim(message, limit=SUMMARY_LIMIT):
    if len(message) <= limit:
        return message
    return message[:limit - 40].rstrip() + "\n  … (truncated for Telegram)\n"


# --------------------------------------------------------------------------- #
# write-back (only with --write)
# --------------------------------------------------------------------------- #
def apply_write(venues, findings, results, date):
    applied = []
    by_id = {f["id"]: f for f in findings}
    for v in venues:
        if v.get("status") != "open":
            continue
        f = by_id.get(v["id"])
        if f and f["verdict"] == "closed":  # only CLEAR closures, never 'relocated'
            v["status"] = "closed"
            v["statusNote"] = f"closed — checked {date}"
            applied.append(v["name"])
        elif results.get(v["id"], ("", ""))[0] == "ok":
            v["statusNote"] = f'open — checked {date}'
    VENUES.write_text(json.dumps(venues, indent=1, ensure_ascii=False) + "\n")
    return applied


# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Monthly Trolley Square venue watch.")
    ap.add_argument("--write", action="store_true",
                    help="apply CLEAR closures (and refresh checked-date) to venues.json")
    ap.add_argument("--no-network", action="store_true",
                    help="skip all network calls; still prints a summary")
    ap.add_argument("--no-browser", action="store_true",
                    help="disable the real-browser fallback for bot-blocked pages")
    ap.add_argument("--out", default="tools/monthly-report.json",
                    help="where to write the full JSON report (under the repo)")
    args = ap.parse_args()

    date = dt.date.today().isoformat()
    if not VENUES.exists():
        sys.exit(f"missing {VENUES}")
    venues = json.loads(VENUES.read_text())

    poly = None
    if AREA.exists():
        poly = json.loads(AREA.read_text()).get("polygon")
    if not poly:
        sys.exit(f"missing or malformed polygon in {AREA}")

    print(f"monthly venue check — {date} "
          f"({len(venues)} venues, geofence {len(poly)} corners)", file=sys.stderr)

    results = recheck_venues(venues, offline=args.no_network)
    # Fallback: re-try bot-blocked pages in a real browser (bounded; skipped offline or
    # with --no-browser). A no-block run never reaches this.
    br_attempted = br_read = 0
    br_note = None
    if not args.no_network and not args.no_browser:
        br_attempted, br_read, _capped, br_note = browser_recheck(venues, results)
    findings = collect_findings(venues, results)
    new_venues, suppressed = find_new_venues(venues, poly, offline=args.no_network)
    suppressed = suppressed or 0

    message = build_summary(date, findings, new_venues, results, venues, suppressed,
                            browser_note=br_note)
    message = trim(message)

    # full machine-readable report, always to scratch, plus the --out copy
    SCRATCH.mkdir(parents=True, exist_ok=True)
    report = {
        "date": date, "geofence_corners": len(poly),
        "venues_total": len(venues),
        "open_checked": sum(1 for v in venues if v.get("status") == "open"),
        "findings": findings, "new_venues": new_venues,
        "new_suppressed_known_closed": suppressed or 0,
        "os_unavailable": new_venues is None,
        "browser": {"attempted": br_attempted, "read": br_read, "note": br_note},
        "recheck": {vid: {"verdict": r[0], "reason": r[1]}
                    for vid, r in results.items()},
        "summary": message,
    }
    SCRATCH.joinpath(f"monthly-check-{date}.json").write_text(
        json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    (ROOT / args.out).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / args.out).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")

    if args.write:
        applied = apply_write(venues, findings, results, date)
        print(f"wrote venues.json — closed: {', '.join(applied) or 'none'}", file=sys.stderr)

    # the summary is the product. It always prints.
    print(message)
    return 0


if __name__ == "__main__":
    sys.exit(main())
