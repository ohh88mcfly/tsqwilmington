#!/usr/bin/env python3
"""
draft-from-websites.py — draft happy-hour / brunch / hours fields for venues.json
by reading each venue's OWN website.

WHAT THIS DOES
  Reads venues.json, fetches each venue's own site (homepage + at most a couple of
  linked pages whose text or href mentions happy hour / brunch / menu / hours),
  and pulls out the FACTS: which days, what times.

WHAT THIS DOES NOT DO
  - It never writes to venues.json. Output goes to tools/drafts/drafts.json and
    tools/drafts/DRAFTS.md for a human to review and copy across by hand.
  - It never invents a value. If it cannot parse a time out of the text it says so
    and hands you the snippet instead.
  - It does not copy the venue's marketing prose. The `deal` field in venues.json is
    a paraphrase you write; the script only quotes the surrounding text as evidence
    so you can see what it was reading. Facts are not copyrightable; their wording is.

POLITE-CRAWLER RULES (deliberate, not optional)
  - honours robots.txt (skips the venue entirely if disallowed)
  - one request per second, sequential, never parallel
  - identifies itself with a contact address in the User-Agent
  - caps pages per venue so a big site cannot be walked

USAGE
  python3 tools/draft-from-websites.py                 # all venues with a website
  python3 tools/draft-from-websites.py --limit 5       # first 5 only, for a smoke test
  python3 tools/draft-from-websites.py --only grotto-pizza
  python3 tools/draft-from-websites.py --refresh       # ignore the page cache

No third-party packages: standard library only.
"""

import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VENUES = ROOT / "venues.json"
OUTDIR = HERE / "drafts"

# A real contact address so a webmaster can reach you. CHANGE THIS to a mailbox that
# actually exists before running against the open web.
CONTACT = "corrections@tsqwilmington.com"
UA = (f"TSQWilmingtonDataPass/1.0 (+https://tsqwilmington.com; "
      f"data correction contact: {CONTACT})")

MAX_PAGES_PER_VENUE = 3
DELAY_SECONDS = 1.0
TIMEOUT = 12

DAY_CODES = {"mo": "mo", "tu": "tu", "we": "we", "th": "th", "fr": "fr",
             "sa": "sa", "su": "su"}
DAY_WORDS = {
    "mon": "mo", "monday": "mo", "tue": "tu", "tues": "tu", "tuesday": "tu",
    "wed": "we", "weds": "we", "wednesday": "we", "thu": "th", "thur": "th",
    "thurs": "th", "thursday": "th", "fri": "fr", "friday": "fr",
    "sat": "sa", "saturday": "sa", "sun": "su", "sunday": "su",
}
DAY_ORDER = ["mo", "tu", "we", "th", "fr", "sa", "su"]

# ---------------------------------------------------------------- fetch (polite)

_robots_cache = {}


def robots_allows(url):
    """True if robots.txt permits fetching this URL. Fails OPEN only on a network
    error; an explicit Disallow always wins."""
    parts = urllib.parse.urlsplit(url)
    root = f"{parts.scheme}://{parts.netloc}"
    if root not in _robots_cache:
        rp = urllib.robotparser.RobotFileParser()
        rp.set_url(root + "/robots.txt")
        try:
            rp.read()
        except Exception:
            _robots_cache[root] = None      # unreachable robots.txt -> treat as allow
            return True
        _robots_cache[root] = rp
    rp = _robots_cache[root]
    if rp is None:
        return True
    return rp.can_fetch(UA, url)


def fetch(url, cache_dir, refresh=False):
    """Fetch a URL with a disk cache. Returns (text, final_url) or (None, reason)."""
    key = re.sub(r"[^A-Za-z0-9]+", "_", url)[:120]
    cached = cache_dir / (key + ".html")
    if cached.exists() and not refresh:
        return cached.read_text(encoding="utf-8", errors="replace"), url

    if not robots_allows(url):
        return None, "robots-disallow"

    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "en-US,en;q=0.9",
    })
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            ctype = r.headers.get("Content-Type", "")
            if "html" not in ctype and "text" not in ctype:
                return None, f"not-html ({ctype})"
            raw = r.read(3_000_000)
            final = r.geturl()
    except urllib.error.HTTPError as e:
        return None, f"http-{e.code}"
    except Exception as e:
        return None, f"error: {type(e).__name__}"
    finally:
        time.sleep(DELAY_SECONDS)           # be a good citizen regardless of outcome

    for enc in ("utf-8", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", "replace")

    cache_dir.mkdir(parents=True, exist_ok=True)
    cached.write_text(text, encoding="utf-8")
    return text, final


# ---------------------------------------------------------------- html -> text

def to_text(raw_html):
    t = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw_html,
               flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def interesting_links(raw_html, base):
    """Same-origin links whose text or href hints at the pages we care about."""
    out = []
    for m in re.finditer(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>',
                         raw_html, flags=re.S | re.I):
        href, label = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        blob = (href + " " + label).lower()
        if re.search(r"happy[\s\-_]?hour|brunch|menu|hours|specials?", blob):
            full = urllib.parse.urljoin(base, href)
            if urllib.parse.urlsplit(full).netloc == urllib.parse.urlsplit(base).netloc:
                out.append(full)
    seen, uniq = set(), []
    for u in out:
        u = u.split("#")[0]
        if u not in seen and not re.search(r"\.(pdf|jpg|png|zip)$", u, re.I):
            seen.add(u)
            uniq.append(u)
    return uniq[:MAX_PAGES_PER_VENUE - 1]


# ---------------------------------------------------------------- extraction

def norm_time(h, m, mer):
    h = int(h)
    m = int(m or 0)
    mer = (mer or "").lower()
    if mer == "pm" and h != 12:
        h += 12
    if mer == "am" and h == 12:
        h = 0
    if not mer and 1 <= h <= 11:
        # No am/pm. Brunch/happy hour are daytime, so 1-11 almost certainly means pm.
        h += 12
    if not (0 <= h <= 23 and 0 <= m <= 59):
        return None
    return f"{h:02d}:{m:02d}"


TIME_RE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?"
    r"\s*(?:-|\u2013|\u2014|to|until|till)\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)",
    re.I)


def extract_slots(text):
    """Every start-end time range in the text, with the match position, as
    {'start':HH:MM,'end':HH:MM,'pos':index}."""
    slots = []
    for m in TIME_RE.finditer(text):
        s = norm_time(m.group(1), m.group(2), (m.group(3) or "").replace(".", ""))
        e = norm_time(m.group(4), m.group(5), (m.group(6) or "").replace(".", ""))
        if s and e and s != e:
            slots.append({"start": s, "end": e, "pos": m.start()})
    return slots


def extract_days(text):
    """Day codes mentioned, expanding 'Mon-Fri' style ranges."""
    low = text.lower()
    days = []
    # ranges first
    rng = re.search(
        r"\b(mon|tue|tues|wed|weds|thu|thur|thurs|fri|sat|sun)[a-z]*\s*"
        r"(?:-|\u2013|\u2014|through|thru|to)\s*"
        r"(mon|tue|tues|wed|weds|thu|thur|thurs|fri|sat|sun)[a-z]*", low)
    if rng:
        a, b = DAY_WORDS.get(rng.group(1)), DAY_WORDS.get(rng.group(2))
        if a and b:
            i, j = DAY_ORDER.index(a), DAY_ORDER.index(b)
            span = DAY_ORDER[i:j + 1] if i <= j else DAY_ORDER[i:] + DAY_ORDER[:j + 1]
            days.extend(span)
    for word, code in DAY_WORDS.items():
        if re.search(r"\b" + word + r"\b", low) and code not in days:
            days.append(code)
    return [d for d in DAY_ORDER if d in days]


def snippet_around(text, keyword, width=150):
    """The line(s) containing the keyword, as evidence for a human to check."""
    low = text.lower()
    i = low.find(keyword)
    if i < 0:
        return None
    start = max(0, text.rfind("\n", 0, i) + 1)
    end = text.find("\n", i)
    if end < 0 or end - start > 400:
        end = min(len(text), i + width)
    return re.sub(r"\s+", " ", text[start:end]).strip()[:400]


def find_field(text, keywords):
    """Return a proposal for the first keyword that yields a parseable time.

    The evidence returned is the SAME window the times were read from, so every
    proposed value can be checked against the text that produced it. An earlier
    version quoted only the keyword's own line, which meant the times could not be
    verified at all.
    """
    low = text.lower()
    for kw in keywords:
        i = low.find(kw)
        if i < 0:
            continue
        window = text[max(0, i - 60): i + 260]
        slots = extract_slots(window)
        snap = re.sub(r"\s+", " ", window).strip()
        if not slots:
            return {
                "snippet": snap,
                "proposed": None,
                "confidence": "unparsed",
                "note": "found the words, could not parse a time range — read the snippet",
            }
        best = slots[0]
        # Tie the days to THIS time range: look only 70 chars either side of it. A page
        # that lists every day somewhere would otherwise make any special look 7-day.
        tight = window[max(0, best["pos"] - 45): best["pos"] + 45]
        days = extract_days(tight) or extract_days(window)
        note = None
        if len(days) == 7:
            note = ("the page mentions all seven days near this — probably wrong, "
                    "check the snippet")
        return {
            "snippet": snap,
            "proposed": {"days": days, "start": best["start"], "end": best["end"]},
            "confidence": "high" if 1 <= len(days) <= 6 else "low",
            "note": note,
        }
    return None


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only", action="append")
    ap.add_argument("--refresh", action="store_true")
    args = ap.parse_args()

    venues = json.loads(VENUES.read_text(encoding="utf-8"))
    if args.only:
        venues = [v for v in venues if v["id"] in set(args.only)]
    elif args.limit:
        venues = venues[:args.limit]

    cache_dir = OUTDIR / "cache"
    OUTDIR.mkdir(parents=True, exist_ok=True)

    results, fetched_at = [], datetime.now(timezone.utc).isoformat(timespec="seconds")
    for n, v in enumerate(venues, 1):
        rec = {"id": v["id"], "name": v["name"], "website": v.get("website"),
               "status": None, "pages_read": [], "fields": {}}
        site = v.get("website")
        if not site:
            rec["status"] = "no-website"
            results.append(rec)
            print(f"[{n}/{len(venues)}] {v['name']}: no website on record")
            continue

        text, final = fetch(site, cache_dir, args.refresh)
        if text is None:
            rec["status"] = final          # e.g. robots-disallow / http-403
            results.append(rec)
            print(f"[{n}/{len(venues)}] {v['name']}: {final}")
            continue

        rec["pages_read"].append(final)
        for link in interesting_links(text, final):
            extra, lf = fetch(link, cache_dir, args.refresh)
            if extra:
                rec["pages_read"].append(lf)
                text += "\n" + to_text(extra)

        body = to_text(text)
        hh = find_field(body, ["happy hour", "happy-hour", "happier hour"])
        br = find_field(body, ["brunch"])
        if hh:
            rec["fields"]["happyHour"] = hh
        if br:
            rec["fields"]["brunch"] = br

        rec["status"] = "found" if rec["fields"] else "no-mention"
        results.append(rec)
        got = ", ".join(rec["fields"].keys()) or "nothing"
        print(f"[{n}/{len(venues)}] {v['name']}: {got}")

    (OUTDIR / "drafts.json").write_text(
        json.dumps({"fetchedAt": fetched_at, "results": results},
                   indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    # human-readable review sheet
    lines = ["# Drafts from venue websites", "",
             f"Generated {fetched_at}. **Nothing here has been written to `venues.json`.**",
             "Copy across only what you have checked against the snippet.", "",
             "Facts are not copyrightable; the venue's wording is. Take the times and",
             "days, then write the `deal` text in your own words.", ""]
    for r in results:
        lines.append(f"## {r['name']}")
        if r["status"] != "found":
            lines.append(f"- _{r['status']}_")
            lines.append("")
            continue
        lines.append(f"- source: {r['website']}  ({len(r['pages_read'])} page(s) read)")
        for field, d in r["fields"].items():
            lines.append(f"- **{field}** — confidence `{d['confidence']}`")
            if d.get("proposed"):
                p = d["proposed"]
                lines.append(f"  - proposed: days `{','.join(p['days']) or '—'}` "
                             f"`{p['start']}–{p['end']}`")
            if d.get("note"):
                lines.append(f"  - note: {d['note']}")
            if d.get("snippet"):
                lines.append(f"  - evidence: \u201c{d['snippet']}\u201d")
        lines.append("")
    (OUTDIR / "DRAFTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    found = sum(1 for r in results if r["status"] == "found")
    print(f"\n{found} of {len(results)} venues yielded something.")
    print(f"wrote {OUTDIR/'drafts.json'} and {OUTDIR/'DRAFTS.md'}")
    print("venues.json was NOT modified.")


if __name__ == "__main__":
    sys.exit(main())
