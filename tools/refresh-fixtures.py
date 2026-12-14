#!/usr/bin/env python3
"""Keep Catherine Rooney's Liverpool fixtures in step with the real schedule.

Fetches Liverpool's UPCOMING fixtures from ESPN and diffs them against the
`fixtures` array stored on the venue. Report-only by default; --apply writes.

Why this endpoint: ESPN's normal team-schedule API carries played matches only
(its last event is the most recent kick-off), so it cannot answer "what is next".
The `?fixture=true` variant returns future fixtures as JSON -- no key, no scrape,
no browser. TheSportsDB's free key is behind a 403 bot wall and the ESPN fixtures
page returns 202/0 bytes to a plain fetch, so this is the one free machine-readable
source that works. If it ever stops, the report simply says so instead of guessing.

Times are converted to Eastern (America/New_York) because that is what the page
prints, and a fixture's date is its date in that same zone -- a 20:00 UK kick-off
is 15:00 the same day in Wilmington, but a late US kick-off can land on the next
UTC day, so the zone conversion happens before the date is taken.

    python3 tools/refresh-fixtures.py              # report drift; exit 1 if any
    python3 tools/refresh-fixtures.py --apply      # write + stamp fixturesChecked
    python3 tools/refresh-fixtures.py --days 60 --json
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
VENUES = ROOT / "venues.json"
VENUE_ID = "tsq/catherine-rooney-s"
ET = ZoneInfo("America/New_York")
FEED = ("https://site.web.api.espn.com/apis/site/v2/sports/soccer/all/teams/364/schedule"
        "?fixture=true")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131 Safari/537.36")
SOURCE = "ESPN (fixtures feed); times ET"

LEAGUE_PREFIX = ("English ", "UEFA ")          # "English Premier League" -> "Premier League"
STAGE_FIX = {"Quarterfinals": "Quarter-final", "Semifinals": "Semi-final",
             "Fourth Round": "Fourth round", "Third Round": "Third round",
             "Final": "Final", "League Phase": "League phase"}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def tidy_league(name):
    out = (name or "").strip()
    for pre in LEAGUE_PREFIX:
        if out.startswith(pre):
            out = out[len(pre):]
    return out.strip()


def stage_of(ev, league):
    """The round, for cups only -- ESPN repeats the season name for league games."""
    st = (ev.get("seasonType") or {}).get("name") or ""
    if not st or st == league or "Premier League" in st:
        return None
    return STAGE_FIX.get(st, st)


def fixtures_from_feed(days, today):
    j = fetch(FEED)
    end = today + timedelta(days=days)
    out = []
    for ev in j.get("events", []):
        when = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(ET)
        if when.date() < today or when.date() > end:
            continue
        comp = ev["competitions"][0]
        sides = {c["homeAway"]: (c["team"].get("displayName") or c["team"].get("name") or "")
                 for c in comp["competitors"]}
        home, away = sides.get("home", ""), sides.get("away", "")
        liv_home = "Liverpool" in home
        league = tidy_league((ev.get("league") or {}).get("name"))
        f = {"date": when.strftime("%Y-%m-%d"), "time": when.strftime("%H:%M"),
             "opponent": away if liv_home else home, "home": liv_home, "league": league}
        st = stage_of(ev, league)
        if st:
            f["stage"] = st
        out.append(f)
    out.sort(key=lambda f: (f["date"], f["time"]))
    return out


def key(f):
    return (f.get("date"), f.get("time"), f.get("opponent"),
            bool(f.get("home")), f.get("league"), f.get("stage"))


def describe(f):
    d = datetime.strptime(f["date"], "%Y-%m-%d")
    who = ("Liverpool v " + f["opponent"]) if f.get("home") else (f["opponent"] + " v Liverpool")
    meta = f.get("league", "")
    if f.get("stage"):
        meta += " \u00b7 " + f["stage"]
    return f"{d:%a %d %b} {f.get('time','')} ET  {who}  ({meta})"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=30, help="window from today (default 30)")
    ap.add_argument("--apply", action="store_true", help="write the result to venues.json")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args()

    data = json.loads(VENUES.read_text(encoding="utf-8"))
    rec = next((v for v in data if v.get("id") == VENUE_ID), None)
    if rec is None:
        sys.exit(f"no venue {VENUE_ID} in {VENUES}")

    today = datetime.now(ET).date()
    want = fixtures_from_feed(a.days, today)
    have = rec.get("fixtures") or []
    wk, hk = {key(f) for f in want}, {key(f) for f in have}
    added = [f for f in want if key(f) not in hk]
    removed = [f for f in have if key(f) not in wk]
    in_sync = not added and not removed

    if a.json:
        print(json.dumps({"in_sync": in_sync, "window_days": a.days, "found": len(want),
                          "stored": len(have), "added": added, "removed": removed}, indent=1))
    else:
        print(f"Liverpool, next {a.days} days (to {today + timedelta(days=a.days)}): {len(want)} fixtures")
        for f in want:
            print("   " + describe(f))
        if in_sync:
            print(f"\nin sync with {VENUE_ID} ({len(have)} stored).")
        else:
            print(f"\nDRIFT vs {VENUE_ID} (stored {len(have)}):")
            for f in added:
                print("  + " + describe(f))
            for f in removed:
                print("  - " + describe(f))

    if a.apply:
        bad = [f for f in want if not (f.get("opponent") and f.get("date") and f.get("time"))]
        if bad:
            sys.exit(f"refusing to write: {len(bad)} malformed fixture(s)")
        rec["fixtures"] = want
        rec["fixturesSource"] = SOURCE
        rec["fixturesChecked"] = today.strftime("%Y-%m-%d")
        VENUES.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nwrote {len(want)} fixtures to {VENUE_ID}; fixturesChecked={rec['fixturesChecked']}")
        return 0
    return 1 if not in_sync else 0


if __name__ == "__main__":
    sys.exit(main())
