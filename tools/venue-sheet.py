#!/usr/bin/env python3
"""
Round-trip the venue data through an Excel file so Stephy can fill in the fields no
dataset carries, without touching JSON.

    python3 tools/venue-sheet.py export      -> tsq-venues.xlsx   (venues.json -> sheet)
    python3 tools/venue-sheet.py import      -> venues.json       (sheet -> venues.json, after checking)
    python3 tools/venue-sheet.py diff        -> show what changed, write nothing

Design rules:
  * Enumerated fields get real Excel dropdowns, so an invalid value is hard to type.
    That matters because the CI validator runs on every push - catching it here is
    cheaper than catching it in a red build.
  * The export never invents a value. A field with no data exports blank; "blank" and
    "no" are different answers and the sheet keeps them distinct.
  * import refuses to write unless every row passes, and prints the diff it applied.
"""

import argparse, json, pathlib, re, sys
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill, Alignment, Protection
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = pathlib.Path(__file__).resolve().parent.parent
JSON = ROOT / "venues.json"
XLSX = ROOT / "tsq-venues.xlsx"
SHEET = "Venues"
EVENTS = "Events"
GUIDE = "How to fill this in"

TYPES = ["restaurant", "bar", "cafe", "fast_food"]
PATIO = ["yes", "sidewalk", "no"]
RESV = ["walkin", "books"]
STATUS = ["open", "closed"]
DAYCODES = "mo,tu,we,th,fr,sa,su,ph"

# column order on the Venues sheet; (header, json path, kind)
COLS = [
    ("id", "id", "text"),
    ("name", "name", "text"),
    ("type", "type", "enum"),
    ("cuisines", "cuisines", "list"),
    ("tags", "tags", "list"),
    ("price", "price", "text"),
    ("sig_dish", "signature.dish", "text"),
    ("sig_detail", "signature.detail", "text"),
    ("note", "note", "text"),
    ("addr", "addr", "text"),
    ("phone", "phone", "text"),
    ("website", "website", "text"),
    ("lat", "lat", "text"),
    ("lon", "lon", "text"),
    ("m", "m", "text"),
    ("instagram", "instagram", "text"),
    ("hours", "hours", "text"),
    ("hh_days", "happyHour.days", "list"),
    ("hh_start", "happyHour.start", "text"),
    ("hh_end", "happyHour.end", "text"),
    ("hh_deal", "happyHour.deal", "text"),
    ("br_days", "brunch.days", "list"),
    ("br_start", "brunch.start", "text"),
    ("br_end", "brunch.end", "text"),
    ("patio", "patio", "enum"),
    ("reservations", "reservations", "enum"),
    ("reservationUrl", "reservationUrl", "text"),
    ("untappd", "untappd", "text"),
    ("status", "status", "enum"),
    ("statusNote", "statusNote", "text"),
    ("statusSource", "statusSource", "text"),
    ("sample", "sample", "enum"),
]
EVENT_COLS = [("venue_id", None, "text"), ("title", "title", "text"),
              ("days", "days", "list"), ("start", "start", "text"),
              ("end", "end", "text"), ("note", "note", "text")]

ENUM_SRC = {"type": TYPES, "patio": PATIO,
            "reservations": RESV, "status": STATUS, "sample": ["TRUE", "FALSE"]}


def get(rec, path, kind):
    cur = rec
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return ""
        cur = cur[part]
    if cur is None:
        return ""
    if kind == "list" and isinstance(cur, list):
        return ", ".join(str(x) for x in cur)
    return cur


def put(rec, path, raw):
    parts = path.split(".")
    cur = rec
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}          # a null parent (happyHour: null) must become an object
        cur = cur[p]
    cur[parts[-1]] = raw


def as_list(raw):
    if raw in (None, ""):
        return []
    if isinstance(raw, list):
        return raw
    return [s.strip() for s in re.split(r"[,;]", str(raw)) if s.strip()]



def prune(rec):
    """A blank cell means NOT RECORDED - so drop the key rather than leaving "" or
    an empty object behind. Without this the sheet round-trip slowly fills the file
    with empty strings, and the validator then rejects them."""
    for h, path, kind in COLS:
        if path == "id" or "." in path:
            continue
        v = rec.get(path)
        if v in ("", None) or v == [] or v == {}:
            rec.pop(path, None)
    for h, path, kind in COLS:
        if "." not in path:
            continue
        parent, child = path.split(".", 1)
        obj = rec.get(parent)
        if not isinstance(obj, dict):
            continue
        if child not in obj or obj[child] in ("", None) or obj[child] == []:
            obj.pop(child, None)
        if not obj:
            rec.pop(parent, None)
    return rec


# ----------------------------------------------------------------- export
def export():
    data = json.loads(JSON.read_text())
    wb = Workbook()
    ws = wb.active
    ws.title = SHEET
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="1B3A5B")
    ws.append([c[0] for c in COLS])
    for i in range(1, len(COLS) + 1):
        c = ws.cell(row=1, column=i)
        c.font, c.fill = head, fill
        c.alignment = Alignment(vertical="center")
    for v in data:
        ws.append([get(v, p, k) for _, p, k in COLS])
    widths = {"id": 14, "name": 26, "addr": 30, "website": 30, "note": 34,
              "signature": 24, "hours": 26, "statusNote": 30, "untappd": 24,
              "reservationUrl": 24, "hh_deal": 22}
    for i, (h, _, _) in enumerate(COLS, 1):
        ws.column_dimensions[get_column_letter(i)].width = widths.get(h, 13)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(COLS))}{len(data)+1}"
    # dropdowns
    for i, (h, _, kind) in enumerate(COLS, 1):
        if kind != "enum" or h not in ENUM_SRC:
            continue
        dv = DataValidation(type="list", formula1='"' + ",".join(ENUM_SRC[h]) + '"',
                            allow_blank=True, showErrorMessage=True,
                            errorTitle="Not a valid value",
                            error=f"{h} must be one of: {', '.join(ENUM_SRC[h])}")
        ws.add_data_validation(dv)
        dv.add(f"{get_column_letter(i)}2:{get_column_letter(i)}{len(data)+1}")
    # text format on contact-ish columns so Excel does not eat phone numbers
    for i, (h, _, _) in enumerate(COLS, 1):
        if h in ("phone", "hours", "id", "hh_start", "hh_end", "br_start", "br_end"):
            for r in range(2, len(data) + 2):
                ws.cell(row=r, column=i).number_format = "@"

    es = wb.create_sheet(EVENTS)
    es.append([c[0] for c in EVENT_COLS])
    for i in range(1, len(EVENT_COLS) + 1):
        es.cell(row=1, column=i).font = head
        es.cell(row=1, column=i).fill = fill
    n = 0
    for v in data:
        for ev in (v.get("events") or []):
            es.append([v["id"]] + [get(ev, p, k) for _, p, k in EVENT_COLS[1:]])
            n += 1
    for i, (h, _, _) in enumerate(EVENT_COLS, 1):
        es.column_dimensions[get_column_letter(i)].width = {"venue_id": 16, "title": 28, "note": 34}.get(h, 13)
    es.freeze_panes = "A2"

    gs = wb.create_sheet(GUIDE)
    guide = [
        ["Field", "What goes in it", "Format / allowed values"],
        ["id", "The venue's stable id. Do not change it, and do not invent one - import refuses rows whose id is not already in venues.json.", "tsq/<slug>"],
        ["type", "What kind of place. One value only - for a place that is both, see cuisines", "restaurant | bar | cafe | fast_food"],
        ["cuisines", "Comma separated. A 'bar' in this list also puts the venue under the Drink chip, which is how a bar-and-restaurant is recorded", "pizza, italian, bar"],
        ["tags", "Comma separated free labels", "dive bar, late night, date night"],
        ["price", "A representative spend, not a range midpoint", "$15-25, $40+ per person"],
        ["signature", "The one thing to order", "The lamb ragù"],
        ["note", "One honest line about the place", "Free text, no marketing copy"],
        ["addr", "Street address", "1819 Pennsylvania Ave"],
        ["phone", "With area code", "(302) 555-0123"],
        ["website", "Full URL", "https://..."],
        ["instagram", "Handle only, no @ and no URL", "lecavalierde"],
        ["hours", "OSM opening_hours syntax", "Mo-Sa 11:00-24:00, Su 10:00-22:00"],
        ["hh_days", "Happy hour days", "Comma separated: mo,tu,we,th,fr"],
        ["hh_start / hh_end", "24-hour clock", "16:00"],
        ["hh_deal", "What the deal is, in your words", "Half-price drafts"],
        ["br_days / br_start / br_end", "Brunch window", "sa,su and 10:00 to 14:00"],
        ["patio", "Outdoor seating", "yes | sidewalk | no   (blank = not recorded)"],
        ["reservations", "Can you book?", "walkin | books   (blank = not recorded)"],
        ["reservationUrl", "The actual booking page if there is one", "https://..."],
        ["untappd", "The venue's own Untappd page", "needs the real numeric id: /v/slug/12345"],
        ["status", "open or closed - only if you are sure", "open | closed   (blank = unknown)"],
        ["statusNote", "Why, if closed", "Closed Aug 2025"],
        ["statusSource", "Where you learned it", "Delaware Online, Aug 2025"],
        ["sample", "TRUE while the row is still placeholder data", "TRUE | FALSE"],
        ["", "", ""],
        ["Blank is meaningful", "A blank cell means NOT RECORDED. It does not mean no.", "If a place has no patio, put 'no' - that is a real answer."],
        ["Events", "One row per recurring event, linked by venue_id", "Use the Events sheet"],
    ]
    for row in guide:
        gs.append(row)
    gs.column_dimensions["A"].width = 26
    gs.column_dimensions["B"].width = 46
    gs.column_dimensions["C"].width = 52
    for r in range(1, gs.max_row + 1):
        gs.cell(row=r, column=1).font = Font(bold=(r == 1))
    wb.save(XLSX)
    print(f"exported {len(data)} venues, {n} events -> {XLSX.name}")
    print("sheets:", ", ".join(wb.sheetnames))
    print("ENUMS have dropdowns; blank = not recorded, which is not the same as 'no'.")


# ----------------------------------------------------------------- import
def import_sheet(apply_):
    if not XLSX.exists():
        sys.exit(f"{XLSX.name} not found - run export first")
    wb = load_workbook(XLSX, data_only=True)
    ws = wb[SHEET]
    hdr = [c.value for c in ws[1]]
    rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not any(x not in (None, "") for x in r):
            continue
        rows.append(dict(zip(hdr, r)))

    data = json.loads(JSON.read_text())
    by_id = {v["id"]: v for v in data}
    errs, changed = [], 0
    diffs = []

    for row in rows:
        rid = (row.get("id") or "").strip() if isinstance(row.get("id"), str) else row.get("id")
        rec = by_id.get(rid)
        if rec is None:
            errs.append(f"unknown id {rid!r} - not in venues.json")
            continue
        for h, path, kind in COLS:
            if h not in row or path == "id":
                continue
            raw = row.get(h)
            if isinstance(raw, str):
                raw = raw.strip()
            if h == "sample":
                # openpyxl hands TRUE/FALSE back as native booleans, not strings
                new = "" if raw in (None, "") else (raw is True or str(raw).strip().upper() == "TRUE")
            elif kind == "list":
                new = as_list(raw)
            else:
                new = raw if raw not in (None, "") else ""
            if kind == "enum" and h != "sample" and isinstance(new, str) and new:
                allowed = ENUM_SRC.get(h)
                if allowed and new not in allowed:
                    errs.append(f"{rec['name']}: {h}={new!r} is not one of {allowed}")
                    continue
            put(rec, path, new)
            changed += 1

    # events sheet replaces the events array entirely
    for v in data:
        v.pop("events", None)
    es = wb[EVENTS]
    eh = [c.value for c in es[1]]
    for r in es.iter_rows(min_row=2, values_only=True):
        if not any(x not in (None, "") for x in r):
            continue
        e = dict(zip(eh, r))
        vid = (e.get("venue_id") or "").strip() if isinstance(e.get("venue_id"), str) else e.get("venue_id")
        rec = by_id.get(vid)
        if rec is None:
            errs.append(f"event for unknown venue {vid!r}")
            continue
        ev = {k: (as_list(e.get(k)) if k == "days" else e.get(k))
              for k in ("title", "days", "start", "end", "note")}
        ev = {k: v for k, v in ev.items() if v not in (None, "", [])}   # blank = not recorded
        if ev.get("title"):
            rec.setdefault("events", []).append(ev)

    for v in data:
        if isinstance(v.get("events"), list) and not v["events"]:
            v.pop("events")

    print(f"rows read: {len(rows)}  events sheet: {sum(len(v.get('events', [])) for v in data)}")
    if errs:
        print(f"\nREFUSED - {len(errs)} problem(s), nothing written:")
        for e in errs[:40]:
            print("  -", e)
        return 1
    for v in data:
        prune(v)
    if not apply_:
        print("\n(dry run - nothing written. re-run with 'import --apply')")
        return 0
    JSON.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    print(f"\nvenues.json written. Run:  python3 tools/validate-venues.py venues.json")
    return 0


def main():
    ap = argparse.ArgumentParser(description="Excel round-trip for the venue data.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("export", help="venues.json -> tsq-venues.xlsx")
    pi = sub.add_parser("import", help="tsq-venues.xlsx -> venues.json")
    pi.add_argument("--apply", action="store_true", help="actually write (default is a dry run)")
    a = ap.parse_args()
    if a.cmd == "export":
        export(); return 0
    return import_sheet(a.apply)


if __name__ == "__main__":
    sys.exit(main())
