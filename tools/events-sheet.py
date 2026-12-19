#!/usr/bin/env python3
"""
Import the WEEKLY EVENTS sheet (events-template.xlsx) into venues.json.

    python3 tools/events-sheet.py diff    -> show what would change, write nothing
    python3 tools/events-sheet.py import  -> append events to each venue, then report

Design rules:
  * Weekly events are NOT happy hour and NOT brunch. Those live in v.happyHour and
    v.brunch. This sheet fills v.events -- recurring things a venue puts on (trivia,
    karaoke, live music, a Tuesday burger deal). Never cross-populate.
  * The sheet speaks three-letter days ("Mon", "Fri, Sat"); the JSON speaks the
    two-letter codes validate-venues.py enforces (mo,tu,we,th,fr,sa,su). This script
    is the only place that translation happens.
  * Import APPENDS and never overwrites: an event already present (same venue, days,
    start, end, title) is skipped, so re-running the same sheet is a no-op.
  * Refuses to write anything unless every row passes. A half-imported sheet is worse
    than a rejected one.
  * Blank end = omitted key, not "". validate-venues.py treats an empty string as a
    malformed time; omitting it is the honest encoding of "no end time".
"""

import argparse, json, pathlib, re, sys
from datetime import time as Time, datetime as DateTime

from openpyxl import load_workbook

ROOT = pathlib.Path(__file__).resolve().parent.parent
JSON = ROOT / "venues.json"
SHEET_NAME = "Events"

# Sheet says "Mon"; the JSON and the CI validator say "mo".
DAY3 = {"mon": "mo", "tue": "tu", "wed": "we", "thu": "th", "fri": "fr", "sat": "sa", "sun": "su"}
NOTE_MAX = 110
TIME_RE = re.compile(r"^([01]?\d|2[0-4]):([0-5]\d)$")


def cells(row):
    return list(row) + [None] * (7 - len(row))


def as_hhmm(v):
    """Excel stores a real time as datetime.time; a typed '00:00' comes back as str."""
    if v is None:
        return None
    if isinstance(v, (Time, DateTime)):
        return f"{v.hour:02d}:{v.minute:02d}"
    s = str(v).strip()
    if not s:
        return None
    return s


def parse_days(raw, where, errors):
    """'Fri, Sat' -> ['fr','sa']."""
    if raw is None or not str(raw).strip():
        errors.append(f"{where}: days is required")
        return None
    out = []
    for tok in str(raw).split(","):
        t = tok.strip().lower()
        if not t:
            errors.append(f"{where}: days has an empty entry in {raw!r}")
            continue
        if t in DAY3:
            code = DAY3[t]
        elif t[:3] in DAY3 and len(t) >= 3:
            code = DAY3[t[:3]]
        elif t in DAY3.values():
            code = t                      # already a 2-letter code; tolerate it
        else:
            errors.append(f"{where}: {tok.strip()!r} is not a day (use Mon, Tue, Wed, Thu, Fri, Sat, Sun)")
            continue
        if code not in out:
            out.append(code)
    return out or None


def read_sheet(path, venues_by_id, errors):
    wb = load_workbook(path, data_only=True)
    if SHEET_NAME not in wb.sheetnames:
        errors.append(f"{path.name}: no sheet named {SHEET_NAME!r}")
        return []
    ws = wb[SHEET_NAME]
    header = [str(c.value).strip() if c.value else "" for c in ws[1]]
    expect = ["Venue ID", "Venue name (for you — the ID above is what matters)", "Days", "Start", "End", "Event title", "Note"]
    for i, (want, got) in enumerate(zip(expect, header), start=1):
        if want.lower() != got.lower():
            errors.append(f"column {i} is {got!r}, expected {want!r} — columns are mapped by name")

    events = []
    for n, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        vid, _vname, days, start, end, title, note = cells(row)
        if all(c is None or str(c).strip() == "" for c in (vid, days, start, end, title, note)):
            continue
        where = f"row {n}"
        vid = (str(vid).strip() if vid else "")
        if not vid:
            errors.append(f"{where}: Venue ID is blank")
            continue
        if vid not in venues_by_id:
            errors.append(f"{where}: Venue ID {vid!r} is not in venues.json")
            continue
        title = (str(title).strip() if title else "")
        if not title:
            errors.append(f"{where} ({vid}): Event title is blank")
        s = as_hhmm(start)
        e = as_hhmm(end)
        if s is None:
            errors.append(f"{where} ({vid}): Start is required")
        elif not TIME_RE.match(s):
            errors.append(f"{where} ({vid}): Start {s!r} is not HH:MM")
        if e is not None and not TIME_RE.match(e):
            errors.append(f"{where} ({vid}): End {e!r} is not HH:MM (leave it blank if unknown)")
        codes = parse_days(days, f"{where} ({vid})", errors)
        note = (str(note).strip() if note is not None and str(note).strip() else None)
        if note and len(note) > NOTE_MAX:
            errors.append(f"{where} ({vid}): note is {len(note)} chars, over the {NOTE_MAX} limit")
        if title:
            # One record per day, always. A "Fri, Sat" cell would otherwise become a
            # single record spanning two nights: it cannot be edited on its own, and the
            # detail view has no honest single date to print for it. Split here, once.
            for code in codes:
                ev = {"days": [code], "start": s, "title": title}
                if e is not None:
                    ev["end"] = e
                if note:
                    ev["note"] = note
                events.append({"row": n, "vid": vid, "ev": ev})
    return events


def key_of(ev):
    return (tuple(ev.get("days") or []), ev.get("start"), ev.get("end"), (ev.get("title") or "").lower())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["diff", "import"])
    ap.add_argument("--sheet", default=str(ROOT / "events-sheet.xlsx"))
    a = ap.parse_args()

    path = pathlib.Path(a.sheet)
    if not path.exists():
        print(f"no sheet at {path}")
        return 1
    try:
        data = json.loads(JSON.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"cannot read venues.json: {e}")
        return 1
    by_id = {v["id"]: v for v in data}

    errors = []
    events = read_sheet(path, by_id, errors)
    if errors:
        print(f"{len(errors)} problem(s) found — nothing written:\n")
        for e in errors:
            print("  ✗", e)
        return 1

    plan = {}          # vid -> [new events]
    skipped = 0
    for item in events:
        v = by_id[item["vid"]]
        existing = [key_of(e) for e in (v.get("events") or [])]
        if key_of(item["ev"]) in existing:
            skipped += 1
            continue
        plan.setdefault(item["vid"], []).append(item["ev"])

    total_new = sum(len(x) for x in plan.values())
    rows = len({i["row"] for i in events})
    print(f"sheet: {rows} event rows -> {len(events)} per-day records | new: {total_new} | already present: {skipped} | venues touched: {len(plan)}")
    for vid, evs in plan.items():
        print(f"\n  {by_id[vid]['name']}  ({vid})")
        for ev in evs:
            days = ",".join(ev["days"])
            span = ev["start"] + ("-" + ev["end"] if ev.get("end") else "")
            print(f"     + {days:<14} {span:<12} {ev['title']}" + (f"  // {ev['note']}" if ev.get("note") else ""))

    if a.cmd == "diff":
        print("\n(diff only — nothing written)")
        return 0

    for vid, evs in plan.items():
        by_id[vid].setdefault("events", [])
        by_id[vid]["events"].extend(evs)
    # Keep the file's existing formatting. venues.json is 1-space indented and this
    # file is downloaded by every visitor -- reformatting it wholesale turns a 29-event
    # change into a 1,200-line diff nobody can review.
    before = JSON.read_text(encoding="utf-8")
    m = re.search(r"\n( +)\S", before)
    indent = len(m.group(1)) if m else 1
    text = json.dumps(data, indent=indent, ensure_ascii=not any(ord(c) > 127 for c in before))
    JSON.write_text(text.rstrip("\n") + "\n", encoding="utf-8")   # exactly one trailing newline, always
    print(f"\nwrote {total_new} events across {len(plan)} venues to venues.json (indent={indent})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
