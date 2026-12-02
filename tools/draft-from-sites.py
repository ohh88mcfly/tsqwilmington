#!/usr/bin/env python3
"""
Draft happy-hour / brunch / events fields from each venue's OWN website.

WHY THIS EXISTS
    The lifestyle fields (happy hour, brunch, events, patio, reservations) have no
    public dataset. OpenStreetMap carries outdoor_seating on 2 of 42 venues in this
    area and reservation on 2; Google and Yelp both forbid storing their data
    (Google Maps Platform ToS 3.2.3(a) "No Scraping", (b) "No Caching").

    What IS legitimate is reading a venue's own published page and recording the
    FACTS it states. Facts are not copyrightable; only expression is. So this script
    records "Mon-Fri 4-6pm" and never copies the sentence around it.

WHAT IT DELIBERATELY DOES NOT DO
    - It never writes venues.json. Output goes to a separate draft file.
    - It never treats a candidate as fact. Every one carries the exact sentence it
      came from, so a human reads that sentence before believing anything.
    - It never fetches a path a site's robots.txt disallows.

USAGE
    python3 tools/draft-from-sites.py                 # every venue with a website
    python3 tools/draft-from-sites.py --limit 5       # first 5 — try this first
    python3 tools/draft-from-sites.py --only grotto-pizza,kellys-logan-house
    python3 tools/draft-from-sites.py --out drafts.json --delay 2
"""

import argparse
import html as htmlmod
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VENUES = ROOT / "venues.json"

UA = ("tsqwilmington-data-draft/1.0 (+https://ohh88mcfly.github.io/tsqwilmington/; "
      "contact via the site)")

ORDER = ["mo", "tu", "we", "th", "fr", "sa", "su"]
DAYNAME = {"mo": "Mon", "tu": "Tue", "we": "Wed", "th": "Thu", "fr": "Fri", "sa": "Sat", "su": "Sun"}
DAYTOK = {
    "monday": "mo", "mondays": "mo", "mon": "mo", "mo": "mo",
    "tuesday": "tu", "tuesdays": "tu", "tues": "tu", "tue": "tu", "tu": "tu",
    "wednesday": "we", "wednesdays": "we", "weds": "we", "wed": "we", "we": "we",
    "thursday": "th", "thursdays": "th", "thurs": "th", "thur": "th", "thu": "th", "th": "th",
    "friday": "fr", "fridays": "fr", "fri": "fr", "fr": "fr",
    "saturday": "sa", "saturdays": "sa", "sat": "sa", "sa": "sa",
    "sunday": "su", "sundays": "su", "sun": "su", "su": "su",
}
# One source of truth: the regex is built FROM the token list, longest alternative
# first. Building it by hand from prefixes silently missed "wednesday" and
# "saturday" (neither is a prefix + "day"), and the bare two-letter codes matched
# inside words — "from" contains "fr". The \b guards fix that.
DAYRE = r"\b(?:" + "|".join(sorted(DAYTOK, key=len, reverse=True)) + r")\b"


# --------------------------------------------------------------------------- fetch

def fetch(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(900_000)
        enc = r.headers.get_content_charset() or "utf-8"
        return raw.decode(enc, "replace"), r.geturl()


def robots_allows(base, path="/"):
    """Conservative: only refuse when robots.txt says Disallow: / for everyone."""
    try:
        txt, _ = fetch(urllib.parse.urljoin(base, "/robots.txt"), timeout=10)
    except Exception:
        return True, "no robots.txt"
    ua = None
    for line in txt.splitlines():
        line = line.split("#")[0].strip()
        if not line or ":" not in line:
            continue
        k, v = (p.strip() for p in line.split(":", 1))
        k = k.lower()
        if k == "user-agent":
            ua = v.lower()
        elif k == "disallow" and ua in ("*", "tsqwilmington-data-draft") and v.strip() == "/":
            return False, "robots.txt disallows /"
    return True, "allowed"


def to_text(html):
    t = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", t, flags=re.I)
    t = htmlmod.unescape(re.sub(r"<[^>]+>", " ", t))
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


# --------------------------------------------------------------------------- parse

def _meridiem(h, m, mer, hint=None):
    """Return minutes since midnight. '4' + 'pm' -> 16:00. Bare '4' with hint 'pm' -> 16:00."""
    mer = (mer or hint or "").lower()
    if mer.startswith("p") and h < 12:
        h += 12
    if mer.startswith("a") and h == 12:
        h = 0
    return h * 60 + (m or 0)


TIME_RANGE = re.compile(
    r"(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)?\s*(?:-|\u2013|\u2014|to|until|till)\s*"
    r"(\d{1,2})(?::(\d{2}))?\s*([ap]\.?m\.?)",
    re.I)


def parse_times(text):
    """First plausible time range in the text -> (start, end) as 'HH:MM' strings."""
    for m in TIME_RANGE.finditer(text):
        h1, m1, mer1, h2, m2, mer2 = m.groups()
        h1, h2 = int(h1), int(h2)
        if not (0 <= h1 <= 24 and 0 <= h2 <= 24):
            continue
        m1 = int(m1) if m1 else 0
        m2 = int(m2) if m2 else 0
        mer2 = (mer2 or "").replace(".", "")
        # "4-6pm": the meridiem on the end applies to the start too. If the start is
        # later than the end the range crosses noon, so the start is am — except at
        # 12, where "am" would mean midnight and "12-4pm" is really noon-4pm.
        hint = mer2
        if mer1 is None and mer2.lower().startswith("p") and h1 > h2:
            hint = "pm" if h1 == 12 else "am"
        start = _meridiem(h1, m1, mer1, hint)
        end = _meridiem(h2, m2, mer2)
        if end <= start:
            end += 24 * 60  # crosses midnight, e.g. 9pm-1am
        if end > 24 * 60:
            end -= 24 * 60
        if start == end:
            continue
        return f"{start // 60:02d}:{start % 60:02d}", f"{end // 60:02d}:{end % 60:02d}"
    return None, None


def parse_days(text):
    """Day codes from a phrase. Handles daily/weekdays/weekends, ranges, and lists."""
    t = text.lower()
    if re.search(r"\b(daily|every\s?day|7\s*days|all\s*week|nightly)\b", t):
        return ORDER[:]
    if re.search(r"\bweekdays?\b", t):
        return ORDER[:5]
    if re.search(r"\bweekends?\b", t):
        return ORDER[5:]

    found = []
    for m in re.finditer(DAYRE, t):
        code = DAYTOK.get(m.group(0).strip("."))
        if code and code not in found:
            found.append(code)
    if not found:
        return []

    # A range like "mon-fri" or "tuesday through thursday" fills the span.
    rng = re.search(rf"({DAYRE})\s*(?:-|\u2013|to|through|thru|until)\s*({DAYRE})", t)
    if rng:
        a, b = DAYTOK.get(rng.group(1).strip(".")), DAYTOK.get(rng.group(2).strip("."))
        if a in ORDER and b in ORDER:
            i, j = ORDER.index(a), ORDER.index(b)
            span = ORDER[i:j + 1] if i <= j else ORDER[i:] + ORDER[:j + 1]
            return [d for d in ORDER if d in span]
    return [d for d in ORDER if d in found]


SENT_SPLIT = re.compile(r"(?<=[.!?;])\s+|\n+|\s{3,}")


def sentences(text):
    for s in SENT_SPLIT.split(text):
        s = s.strip()
        if 8 < len(s) < 320:
            yield s


def find(text, keywords, need_times=False):
    """First sentence mentioning a keyword that also yields days or times.

    need_times=True demands an actual time RANGE. Happy hour and brunch are time
    windows, so a sentence without one is noise: "sunday funday & brunch" gave a day
    and no hours, and "Open daily til 1 AM, ... weekend brunch with friends" matched
    "daily" in an unrelated clause and produced all seven days.
    """
    for s in sentences(text):
        low = s.lower()
        if not any(k in low for k in keywords):
            continue
        days = parse_days(s)
        start, end = parse_times(s)
        if need_times and not (start and end):
            continue
        if days or start:
            return {"days": days, "start": start, "end": end, "evidence": s}
    return None


def candidate_pages(base, html, max_pages=3):
    """Same-host links that look like they carry happy hour / brunch / events."""
    host = urllib.parse.urlparse(base).netloc
    scored = {}
    for m in re.finditer(r'<a\s[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1), to_text(m.group(2))
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        full = urllib.parse.urljoin(base, href).split("#")[0]
        if urllib.parse.urlparse(full).netloc != host or full == base:
            continue
        blob = (href + " " + text).lower()
        score = sum(w for kw, w in (
            ("happy", 4), ("brunch", 4), ("special", 3), ("events", 3),
            ("whats-on", 3), ("whatson", 3), ("menu", 1), ("hours", 1)) if kw in blob)
        if score:
            scored[full] = max(scored.get(full, 0), score)
    return [u for u, _ in sorted(scored.items(), key=lambda kv: -kv[1])][:max_pages]


def scan_pages(pages):
    """pages: [(url, text)]. Returns the first candidate per field, with its page."""
    best = {"happyHour": None, "brunch": None, "events": []}
    seen_kinds = set()
    for url, text in pages:
        if best["happyHour"] is None:
            c = find(text, ["happy hour", "happy hrs", "happyhour"], need_times=True)
            if c:
                c["found_on"] = url
                best["happyHour"] = c
        if best["brunch"] is None:
            c = find(text, ["brunch"], need_times=True)
            if c:
                c["found_on"] = url
                best["brunch"] = c
        for kind in ("trivia", "karaoke", "live music", "open mic", "bingo", "quiz night"):
            if kind in seen_kinds:
                continue
            c = find(text, [kind])
            if c:
                c["found_on"] = url
                best["events"].append({"kind": kind, "candidate": c})
                seen_kinds.add(kind)
    return best


# --------------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description="Draft lifestyle fields from venue websites.")
    ap.add_argument("--out", default="draft-from-sites.json")
    ap.add_argument("--limit", type=int, default=0, help="only the first N venues with a website")
    ap.add_argument("--only", default="", help="comma-separated venue ids")
    ap.add_argument("--delay", type=float, default=1.5, help="seconds between requests (be polite)")
    ap.add_argument("--pages", type=int, default=3,
                    help="extra same-host pages per venue to check (happy hour, specials, menus)")
    args = ap.parse_args()

    venues = json.loads(VENUES.read_text())
    only = {x.strip() for x in args.only.split(",") if x.strip()}
    todo = [v for v in venues if v.get("website") and (not only or v["id"] in only)]
    if args.limit:
        todo = todo[:args.limit]

    out = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "warning": ("CANDIDATES ONLY — nothing here is verified. Read the 'evidence' "
                    "sentence before copying anything into venues.json. Facts are fine "
                    "to record; do not copy marketing prose."),
        "source": str(VENUES.name),
        "venues": [],
    }
    print(f"scanning {len(todo)} venue website(s)\n")

    for i, v in enumerate(todo, 1):
        rec = {"id": v["id"], "name": v["name"], "website": v["website"]}
        tag = f"[{i}/{len(todo)}] {v['name'][:30]:32}"
        ok, why = robots_allows(v["website"])
        if not ok:
            rec["status"] = "skipped-robots"
            rec["detail"] = why
            print(f"{tag} skipped ({why})")
            out["venues"].append(rec)
            continue
        try:
            raw, final = fetch(v["website"])
        except urllib.error.HTTPError as e:
            rec["status"] = "fetch-failed"; rec["detail"] = f"HTTP {e.code}"
            print(f"{tag} HTTP {e.code}")
            out["venues"].append(rec); time.sleep(args.delay); continue
        except Exception as e:
            rec["status"] = "fetch-failed"; rec["detail"] = f"{type(e).__name__}: {e}"
            print(f"{tag} {type(e).__name__}")
            out["venues"].append(rec); time.sleep(args.delay); continue

        text = to_text(raw)
        rec["status"] = "ok"
        rec["final_url"] = final
        rec["text_chars"] = len(text)
        pages = [(final, text)]

        subs = candidate_pages(final, raw, max_pages=args.pages)
        rec["subpages"] = []
        for u in subs:
            ok2, why2 = robots_allows(u)
            if not ok2:
                rec["subpages"].append({"url": u, "status": "skipped-robots"})
                continue
            try:
                raw2, final2 = fetch(u)
                t2 = to_text(raw2)
                pages.append((final2, t2))
                rec["subpages"].append({"url": final2, "status": "ok", "chars": len(t2)})
            except Exception as e:
                rec["subpages"].append({"url": u, "status": type(e).__name__})
            time.sleep(args.delay)

        found = scan_pages(pages)
        rec["happyHour"] = found["happyHour"]
        rec["brunch"] = found["brunch"]
        rec["events"] = found["events"]
        hits = sum(1 for k in ("happyHour", "brunch") if rec[k]) + len(rec["events"])
        rec["candidates_found"] = hits
        print(f"{tag} {len(text):>6} chars + {len(subs)} subpage(s)  ->  {hits} candidate(s)")
        out["venues"].append(rec)
        time.sleep(args.delay)

    dest = ROOT / args.out
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    got = [r for r in out["venues"] if r.get("candidates_found")]
    print(f"\nwrote {dest}")
    print(f"  scanned ok:      {sum(1 for r in out['venues'] if r.get('status') == 'ok')}")
    print(f"  fetch failed:    {sum(1 for r in out['venues'] if r.get('status') == 'fetch-failed')}")
    print(f"  with candidates: {len(got)}")
    print("\nNEXT: open the file and read the 'evidence' sentence for each candidate.")
    print("Nothing has been written to venues.json — that stays a human decision.")


if __name__ == "__main__":
    sys.exit(main())
