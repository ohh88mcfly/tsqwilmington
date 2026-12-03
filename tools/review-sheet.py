#!/usr/bin/env python3
"""
Build the review workbook for Stephy to work through by hand.

Two sheets, because there are two separate decisions:
  Candidates    - places inside his drawn outline that the guide does not have
  Current       - the 32 venues already in venues.json, against his outline

Decisions are dropdowns, blank is the default, and nothing is applied anywhere. The
point of this file is to capture his judgement, not to guess at it.

The 84 food-shaped candidates are ALL listed - including the ones that are obviously
not venues (a supplement store, an event). Dropping them automatically would be me
making a judgement call on his behalf, and the flag column already says which they
are. His time is worth more than my filter's precision.
"""

import json, pathlib, re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tsq-review.xlsx"

AREA = json.loads((ROOT / "tools/target-area.json").read_text())
FSQ = json.loads((ROOT / "tools/fsq-area.json").read_text())
VENUES = json.loads((ROOT / "venues.json").read_text())

HEAD = Font(bold=True, color="FFFFFF")
HEADFILL = PatternFill("solid", fgColor="1B3A5B")
NOTE = Font(italic=True, color="585862")
WRAP = Alignment(vertical="top", wrap_text=True)


def in_poly(lat, lon, poly):
    hit = False
    for i in range(len(poly)):
        y1, x1 = poly[i]; y2, x2 = poly[(i + 1) % len(poly)]
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


def miles(a, b, c, d):
    import math
    return math.hypot((a - c) * 69.0, (b - d) * 69.0 * math.cos(math.radians(a)))


# Foursquare's own top-level bucket. Anything outside it is not a place to eat or
# drink, whatever else it sells.
def is_dining(cats):
    txt = " | ".join(cats) if isinstance(cats, list) else str(cats or "")
    return "Dining and Drinking" in txt


def clean_name(n):
    return re.sub(r"\s+", " ", (n or "").strip())


wb = Workbook()

# ---------------------------------------------------------------- Candidates
ws = wb.active
ws.title = "Candidates"
cols = ["Decision", "Name", "Category", "Dist (m)", "Phone", "Website",
        "Looks like a venue?", "Note"]
ws.append(cols)
for c in range(1, len(cols) + 1):
    cell = ws.cell(row=1, column=c)
    cell.font = HEAD; cell.fill = HEADFILL

cands = []
for u in FSQ.get("unmatched_inside", []):
    name = clean_name(u.get("fsq"))
    if not name:
        name = "(no name in FSQ)"
    cats = u.get("categories") or []
    dine = is_dining(cats)
    # obvious noise: no dining bucket, or a name that is not a business name
    junk = bool((not dine)
                or (not re.search(r"[a-zA-Z]{3}", name))
                or (not re.fullmatch(r".*[a-zA-Z].*", name)))
    cands.append((junk, name, "; ".join(cats) if isinstance(cats, list) else str(cats or ""),
                  u.get("m"), u.get("tel"), u.get("website")))

# real dining first, then the flagged ones, each by distance
cands.sort(key=lambda r: (r[0], r[3] if r[3] is not None else 9999))
# Reviewable first: the ones Foursquare itself files under Dining and Drinking. The
# rest go to their own sheet rather than being dropped - mostly they are a locksmith, a
# bank and a salon, but "not a place to eat or drink" is a claim I should not bury.
main = [c for c in cands if not c[0]]
other = [c for c in cands if c[0]]
for junk, name, cats, m, tel, web in main:
    ws.append(["", name, cats, m, tel or "", web or "", "yes", ""])

last = ws.max_row
dv = DataValidation(type="list", formula1='"Add,Skip,Already have"', allow_blank=True)
ws.add_data_validation(dv); dv.add(f"A2:A{last}")
for r in range(2, last + 1):
    for c in (2, 3, 7, 8):
        ws.cell(row=r, column=c).alignment = WRAP
for col, w in zip("ABCDEFGH", (13, 34, 52, 9, 17, 42, 16, 24)):
    ws.column_dimensions[col].width = w
ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:H{last}"
ws.insert_rows(1)
ws["A1"] = (f"{len(main)} places inside your outline that the guide does not have. "
            f"Set Decision to Add / Skip / Already have. Blank means undecided. "
            f"Another {len(other)} POIs that are not food or drink are on the next sheet.")
ws["A1"].font = NOTE
ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=8)

# ---------------------------------------------------------------- Other POIs
ws_o = wb.create_sheet("Other POIs")
colso = ["Decision", "Name", "Category", "Dist (m)", "Phone", "Website"]
ws_o.append(colso)
for c in range(1, len(colso) + 1):
    cell = ws_o.cell(row=1, column=c)
    cell.font = HEAD; cell.fill = HEADFILL
for junk, name, cats, m, tel, web in other:
    ws_o.append(["", name, cats, m, tel or "", web or ""])
lasto = ws_o.max_row
dvo = DataValidation(type="list", formula1='"Add,Skip"', allow_blank=True)
ws_o.add_data_validation(dvo); dvo.add(f"A2:A{lasto}")
for col, w in zip("ABCDEF", (13, 34, 52, 9, 17, 42)):
    ws_o.column_dimensions[col].width = w
ws_o.freeze_panes = "B2"
ws_o.insert_rows(1)
ws_o["A1"] = ("The rest of the POIs inside your outline - Foursquare does not file these "
              "under Dining and Drinking. Listed so nothing is hidden, but you can ignore "
              "this sheet unless you spot something that belongs in the guide.")
ws_o["A1"].font = NOTE
ws_o.merge_cells(start_row=1, start_column=1, end_row=1, end_column=6)

# ---------------------------------------------------------------- Current
ws2 = wb.create_sheet("Current")
cols2 = ["Decision", "Name", "Type", "Address", "Dist from square (mi)",
         "Inside your outline?", "Phone", "Website", "Note"]
ws2.append(cols2)
for c in range(1, len(cols2) + 1):
    cell = ws2.cell(row=1, column=c)
    cell.font = HEAD; cell.fill = HEADFILL

sq = (39.7567, -75.5595)
poly = AREA["polygon"]
rows2 = []
for v in VENUES:
    ins = in_poly(v["lat"], v["lon"], poly)
    rows2.append((0 if ins else 1, miles(sq[0], sq[1], v["lat"], v["lon"]),
                  v["name"], v.get("type", ""), v.get("addr", ""), ins,
                  v.get("phone", ""), v.get("website", "")))
rows2.sort(key=lambda r: (r[0], r[1]))
for _, d, name, typ, addr, ins, tel, web in rows2:
    ws2.append(["", name, typ, addr, round(d, 2), "yes" if ins else "no", tel, web, ""])

last2 = ws2.max_row
dv2 = DataValidation(type="list", formula1='"Keep,Drop"', allow_blank=True)
ws2.add_data_validation(dv2); dv2.add(f"A2:A{last2}")
for col, w in zip("ABCDEFGHI", (13, 34, 13, 38, 22, 22, 17, 40, 22)):
    ws2.column_dimensions[col].width = w
ws2.freeze_panes = "B2"
ws2.auto_filter.ref = f"A1:I{last2}"
ws2.insert_rows(1)
ws2["A1"] = ("The 32 venues already on the guide. 20 of them are ~1 mile away in downtown "
             "Wilmington, so they fall outside your outline. Set Decision to Keep or Drop.")
ws2["A1"].font = NOTE
ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)

# ---------------------------------------------------------------- How to fill in
ws3 = wb.create_sheet("How to fill this in")
for line in [
    ["How to fill in this workbook", ""],
    ["", ""],
    ["Purpose", "Two decisions, nothing is applied automatically. When you're done, "
                "hand it back and the answers become the guide's data."],
    ["Candidates sheet", "Places inside the outline you drew, which the guide does not have. "
                         "Sourced from Foursquare OS Places (Apache 2.0), so names and "
                         "categories come from them, not from the venues."],
    ["Current sheet", "The 32 venues already on the guide, with distance from the square."],
    ["Decision columns", "Pick from the dropdown. Leave blank if you're unsure - blank "
                         "means undecided, and undecided is never treated as no."],
    ["'Looks like a venue?'", "check = probably not a place to eat or drink (it caught a "
                              "supplement store and a St Patrick's Day event). Left in the "
                              "list on purpose - your call, not my filter's."],
    ["Dist (m)", "Distance to the nearest venue already on the guide, in metres. Small "
                 "numbers mean it's on a street you already cover."],
    ["Already have", "Use this where the place IS on the guide under a slightly different "
                     "name - e.g. El Diablo Burritos vs El Diablo Burritos Trolley Square."],
    ["Not verified", "Nothing here is confirmed open. Foursquare data can be stale, so "
                     "closed places will be in the list."],
]:
    ws3.append(line)
ws3.column_dimensions["A"].width = 24
ws3.column_dimensions["B"].width = 88
ws3["A1"].font = Font(bold=True, size=14)
for r in range(3, ws3.max_row + 1):
    ws3.cell(row=r, column=1).font = Font(bold=True)
    ws3.cell(row=r, column=2).alignment = WRAP

wb.save(OUT)
print(f"wrote {OUT}")
print(f"  Candidates: {len(main)} dining-shaped")
print(f"  Other POIs: {len(other)} (not dining)")
print(f"  Current:    {len(rows2)}   (outside outline: {sum(1 for r in rows2 if not r[5])})")
