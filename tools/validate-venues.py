#!/usr/bin/env python3
"""Validate venues.json before it ships.

Checks the shape the app actually reads, plus the things a hand edit gets wrong:
a typo in a day code, a time that will not parse, a swapped lat/lon, a duplicate
id, an unknown key (a silent typo), a rating off its scale, an event with no day.

    python3 tools/validate-venues.py [path/to/venues.json]

Exit code 0 = clean (warnings allowed), 1 = errors found. No dependencies.
"""
import json
import re
import sys
from collections import Counter
from urllib.parse import urlparse

TYPES = {"restaurant", "bar", "cafe", "fast_food"}
DAYCODES = {"mo", "tu", "we", "th", "fr", "sa", "su", "ph"}
REQUIRED = ("id", "name", "type", "lat", "lon", "m")
# Everything the app or the data pass legitimately carries. Anything else is a
# probable typo and is reported — a misspelled key fails silently at runtime.
KNOWN = {
    "id", "name", "type", "cuisines", "hours", "addr", "website", "phone",
    "lat", "lon", "m", "price", "happyHour", "note", "conf",
    "signature", "brunch", "tags", "osmEdited", "osmVersion", "source",
    "osmAgeDays", "osmStale", "status", "statusNote", "statusSource",
    "instagram", "sample", "events", "fixtures", "fixturesSource", "fixturesChecked",
    "music", "musicSource", "musicChecked", "rating",
    "patio", "reservations", "reservationUrl", "untappd",
}
# Trolley Square and 2 km around it. Catches a swapped or mistyped coordinate.
LAT_RANGE = (39.70, 39.81)
LON_RANGE = (-75.62, -75.51)
TIME_RE = re.compile(r"^([01]?\d|2[0-4]):([0-5]\d)$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

errors: list[str] = []
warnings: list[str] = []


def err(where: str, msg: str) -> None:
    errors.append(f"{where}: {msg}")


def warn(where: str, msg: str) -> None:
    warnings.append(f"{where}: {msg}")


def minutes(t: str):
    """'HH:MM' -> minutes past midnight, or None if it will not parse."""
    if not isinstance(t, str):
        return None
    m = TIME_RE.match(t.strip())
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi != 0:
        return None
    return h * 60 + mi


def check_days(where: str, days, label: str = "days") -> None:
    if not isinstance(days, list) or not days:
        err(where, f"{label} must be a non-empty list")
        return
    for i, d in enumerate(days):
        code = str(d).lower().strip()
        if code not in DAYCODES:
            err(where, f"{label}[{i}] {d!r} is not a day code ({', '.join(sorted(DAYCODES))})")
    if len(set(map(str.lower, days))) != len(days):
        warn(where, f"{label} repeats a day")


def check_slot(where: str, obj: dict, label: str, end_required: bool = True) -> None:
    """start must be HH:MM; end must be too, but an event may legitimately omit it."""
    a = minutes(obj.get("start"))
    if a is None:
        err(where, f"{label}.start {obj.get('start')!r} is not HH:MM")
    if obj.get("end") is None:
        if end_required:
            err(where, f"{label}.end is missing")
        return
    b = minutes(obj.get("end"))
    if b is None:
        err(where, f"{label}.end {obj.get('end')!r} is not HH:MM")
    if a is not None and b is not None and a == b:
        warn(where, f"{label} starts and ends at the same time")


def check_url(where: str, u, label: str) -> None:
    p = urlparse(str(u))
    if p.scheme not in ("http", "https") or not p.netloc:
        err(where, f"{label} is not an http(s) URL: {u!r}")


def main(path: str) -> int:
    try:
        raw = open(path, encoding="utf-8").read()
    except OSError as e:
        print(f"cannot read {path}: {e}")
        return 1
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"venues.json is not valid JSON: {e}")
        return 1
    if not isinstance(data, list):
        print("venues.json must be a JSON array of records")
        return 1

    ids = Counter()
    for i, v in enumerate(data):
        if not isinstance(v, dict):
            err(f"record {i}", "is not an object")
            continue
        where = v.get("name") or v.get("id") or f"record {i}"

        for k in REQUIRED:
            if v.get(k) in (None, ""):
                err(where, f"missing required field {k!r}")
        for k in v:
            if k not in KNOWN:
                err(where, f"unknown key {k!r} — typo? (the app will ignore it)")

        ids[str(v.get("id"))] += 1

        if v.get("type") and v["type"] not in TYPES:
            err(where, f"type {v['type']!r} not one of {', '.join(sorted(TYPES))}")

        lat, lon = v.get("lat"), v.get("lon")
        if isinstance(lat, (int, float)) and not (LAT_RANGE[0] <= lat <= LAT_RANGE[1]):
            err(where, f"lat {lat} is outside Trolley Square {LAT_RANGE} (swapped with lon?)")
        if isinstance(lon, (int, float)) and not (LON_RANGE[0] <= lon <= LON_RANGE[1]):
            err(where, f"lon {lon} is outside Trolley Square {LON_RANGE} (swapped with lat?)")
        if isinstance(v.get("m"), (int, float)) and not (0 <= v["m"] <= 5000):
            warn(where, f"distance {v['m']} m looks wrong")

        if "cuisines" in v and not isinstance(v["cuisines"], list):
            err(where, "cuisines must be a list")
        if v.get("hours") and not re.search(r"\d{1,2}:\d{2}", str(v["hours"])):
            warn(where, f"hours {v['hours']!r} has no HH:MM in it — check the OSM tag")
        if v.get("website"):
            check_url(where, v["website"], "website")

        hh = v.get("happyHour")
        if hh is not None:
            if not isinstance(hh, dict):
                err(where, "happyHour must be an object or null")
            else:
                check_days(where, hh.get("days"), "happyHour.days")
                check_slot(where, hh, "happyHour")

        br = v.get("brunch")
        if br is not None:
            if not isinstance(br, dict):
                err(where, "brunch must be an object or null")
            else:
                check_days(where, br.get("days"), "brunch.days")
                check_slot(where, br, "brunch")

        ev = v.get("events")
        if ev is not None:
            if not isinstance(ev, list):
                err(where, "events must be a list")
            else:
                for j, e in enumerate(ev):
                    el = f"events[{j}]"
                    if not isinstance(e, dict):
                        err(where, f"{el} is not an object")
                        continue
                    if not str(e.get("title") or "").strip():
                        err(where, f"{el} has no title")
                    check_days(where, e.get("days"), f"{el}.days")
                    if e.get("start") is not None:
                        check_slot(where, e, el, end_required=False)
                    elif e.get("end") is not None:
                        err(where, f"{el} has an end but no start")

        # Fixtures are dated one-offs (a Liverpool match), not weekly events: they
        # carry a date instead of days. A `days` entry here would repeat every week.
        fx = v.get("fixtures")
        if fx is not None:
            if not isinstance(fx, list):
                err(where, "fixtures must be a list")
            else:
                for j, f in enumerate(fx):
                    fl = f"fixtures[{j}]"
                    if not isinstance(f, dict):
                        err(where, f"{fl} is not an object")
                        continue
                    if not str(f.get("opponent") or "").strip():
                        err(where, f"{fl} has no opponent")
                    if not DATE_RE.match(str(f.get("date") or "")):
                        err(where, f"{fl}.date must be YYYY-MM-DD, got {f.get('date')!r}")
                    if f.get("time") is not None and minutes(f.get("time")) is None:
                        err(where, f"{fl}.time must be HH:MM, got {f.get('time')!r}")
                    if not isinstance(f.get("home"), bool):
                        err(where, f"{fl}.home must be true (at home) or false (away)")
                    if not str(f.get("league") or "").strip():
                        err(where, f"{fl} has no league")

        # `music` is the same shape of thing as a fixture — a dated one-off — and it
        # exists so a band on 31 December has somewhere to live that is not `events`
        # (which repeats weekly). `act` is optional on purpose: a venue we know has
        # music on a schedule but whose page does not name the band still gets a row,
        # and the app reads a missing act as "Live Music".
        mu = v.get("music")
        if mu is not None:
            if not isinstance(mu, list):
                err(where, "music must be a list")
            else:
                for j, m in enumerate(mu):
                    ml = f"music[{j}]"
                    if not isinstance(m, dict):
                        err(where, f"{ml} is not an object")
                        continue
                    if "days" in m:
                        err(where, f"{ml} has days — a dated entry must not repeat weekly")
                    if not DATE_RE.match(str(m.get("date") or "")):
                        err(where, f"{ml}.date must be YYYY-MM-DD, got {m.get('date')!r}")
                    if m.get("time") is not None and minutes(m.get("time")) is None:
                        err(where, f"{ml}.time must be HH:MM, got {m.get('time')!r}")
                    for k in ("act", "venue", "note"):
                        if m.get(k) is not None and not str(m[k]).strip():
                            err(where, f"{ml}.{k} is present but empty")

        rt = v.get("rating")
        if rt is not None:
            if not isinstance(rt, dict):
                err(where, "rating must be an object or null")
            else:
                s = rt.get("score")
                if not isinstance(s, (int, float)) or not (0 <= s <= 5):
                    err(where, f"rating.score {s!r} must be a number 0–5")
                c = rt.get("count")
                if c is not None and (not isinstance(c, int) or c < 0):
                    err(where, f"rating.count {c!r} must be a non-negative integer")
                if rt.get("url"):
                    check_url(where, rt["url"], "rating.url")
                if rt.get("checked") and not DATE_RE.match(str(rt["checked"])):
                    err(where, f"rating.checked {rt['checked']!r} must be YYYY-MM-DD "
                               "(it is the day the score was read, and the app hides "
                               "a score older than 120 days)")

        ig = v.get("instagram")
        if ig and not re.match(r"^(@?[A-Za-z0-9._]{1,30}|https?://\S+)$", str(ig)):
            warn(where, f"instagram {ig!r} is neither a handle nor a URL")

        if not v.get("sample") and not v.get("osmEdited"):
            warn(where, "neither sample nor osm provenance — where did this come from?")

    for dup, n in ids.items():
        if n > 1:
            err("ids", f"id {dup!r} appears {n} times")

    print(f"{path} — {len(data)} records")
    for e in errors:
        print(f"  ERROR    {e}")
    for w in warnings:
        print(f"  warning  {w}")
    if errors:
        print(f"\nFAIL — {len(errors)} error(s), {len(warnings)} warning(s)")
        return 1
    print(f"\nOK — 0 errors, {len(warnings)} warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "venues.json"))
