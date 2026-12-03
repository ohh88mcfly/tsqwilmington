#!/usr/bin/env python3
"""
Build the review workbook for Stephy to work through by hand.

Food and drink only. Two sheets:
  Candidates - places inside the drawn outline, from Foursquare AND Overture, that the
               guide does not have. Both sources are permissive (Apache 2.0 and CDLA
               Permissive 2.0), so this is storable data.
  Current    - the 32 venues already in venues.json, against his outline.

Decisions are dropdowns, blank is the default and means undecided, and nothing here is
applied to the site. The point of the file is to capture his judgement, not guess at it.

The two sources are merged on name overlap, keeping whichever has the fuller record and
recording which it came from - the same place often appears in both under slightly
different names.
"""

import json, math, pathlib, re
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "tsq-review.xlsx"

AREA = json.loads((ROOT / "tools/target-area.json").read_text())
FSQ = json.loads((ROOT / "tools/fsq-area.json").read_text())
OV = json.loads((ROOT / "tools/overture-area.json").read_text())
VENUES = json.loads((ROOT / "venues.json").read_text())

HEAD = Font(bold=True, color="FFFFFF")
HEADFILL = PatternFill("solid", fgColor="1B3A5B")
NOTE = Font(italic=True, color="585862")
WRAP = Alignment(vertical="top", wrap_text=True)
CLOSEDFILL = PatternFill("solid", fgColor="F3D9D9")

# A place to eat or drink. Deliberately narrow: the earlier version of this file used a
# loose regex and pulled in a supplement store and a St Patrick's Day event, which cost
# Stephy review time. Food retail is in (wine shops, markets) because a wine bar and a
# wine shop are the same errand.
FOOD = re.compile(
    r"restaurant|^bar$|cafe|coffee|pizza|brewery|brewpub|^pub$|food|diner|bakery|taco|"
    r"sandwich|deli|ice_cream|juice|smoothie|bistro|grill|steak|seafood|dessert|tea|wine|"
    r"beer|tavern|kitchen|eatery|brunch|breakfast|donut|bagel|casual_eatery",
    re.I)


def in_poly(lat, lon, poly):
    hit = False
    for i in range(len(poly)):
        y1, x1 = poly[i]; y2, x2 = poly[(i + 1) % len(poly)]
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


def norm(s):
    s = (s or "").lower()
    s = re.sub(r"\b(the|a|an|and|&|of|at|on|inc|llc|restaurant|bar|grill|cafe|kitchen)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def same(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = set(na.split()), set(nb.split())
    return len(ta & tb) / len(ta | tb) >= 0.5


def miles(a, b, c, d):
    return math.hypot((a - c) * 69.0, (b - d) * 69.0 * math.cos(math.radians(a)))


# ---------------------------------------------------------------- collect
recs = []

# Foursquare: its own Dining and Drinking bucket only, so the classification is theirs.
for u in FSQ.get("unmatched_inside", []):
    cats = u.get("categories") or []
    if "Dining and Drinking" not in " ".join(cats):
        continue
    name = re.sub(r"\s+", " ", (u.get("fsq") or "").strip())
    if not name:
        continue
    recs.append({"name": name, "cat": "; ".join(cats), "m": u.get("m"),
                 "phone": u.get("tel") or "", "web": u.get("website") or "",
                 "src": ["Foursquare"], "open": "unknown"})

# Overture: inside the polygon, food shaped. operating_status is the reason to keep it.
for r in OV.get("places", []):
    if not FOOD.search(r.get("basic") or ""):
        continue
    name = re.sub(r"\s+", " ", (r.get("name") or "").strip())
    if not name:
        continue
    status = {"open": "open", "permanently_closed": "CLOSED"}.get(r.get("status"), "unknown")
    lat, lon = float(r["lat"]), float(r["lon"])
    nearest = min((miles(lat, lon, v["lat"], v["lon"]) for v in VENUES), default=0)
    hit = next((c for c in recs if same(c["name"], name)), None)
    if hit:
        hit["src"].append("Overture")
        if status != "unknown":
            hit["open"] = status
        if not hit["phone"]:
            hit["phone"] = r.get("phone") or ""
        if not hit["web"]:
            hit["web"] = r.get("website") or ""
    else:
        recs.append({"name": name, "cat": r.get("basic") or "", "m": round(nearest * 1609.34),
                     "phone": r.get("phone") or "", "web": r.get("website") or "",
                     "src": ["Overture"], "open": status})

# drop anything already on the guide under a near enough name
recs = [c for c in recs if not any(same(c["name"], v["name"]) for v in VENUES)]
recs.sort(key=lambda c: (c["open"] == "CLOSED", c["m"] if c["m"] is not None else 9999))

# ---------------------------------------------------------------- workbook
wb = Workbook()
ws = wb.active
ws.title = "Candidates"
cols = ["Decision", "Name", "Category", "Dist (m)", "Phone", "Website",
        "Source", "Open?", "Note"]
ws.append(cols)
for c in range(1, len(cols) + 1):
    cell = ws.cell(row=1, column=c)
    cell.font = HEAD; cell.fill = HEADFILL
for c in recs:
    ws.append(["", c["name"], c["cat"], c["m"], c["phone"], c["web"],
               " + ".join(c["src"]), c["open"], ""])

last = ws.max_row
dv = DataValidation(type="list", formula1='"Add,Skip,Already have"', allow_blank=True)
ws.add_data_validation(dv); dv.add(f"A2:A{last}")
for r in range(2, last + 1):
    for col in (2, 3, 9):
        ws.cell(row=r, column=col).alignment = WRAP
    if ws.cell(row=r, column=8).value == "CLOSED":
        for col in range(1, 10):
            ws.cell(row=r, column=col).fill = CLOSEDFILL
for col, w in zip("ABCDEFGHI", (13, 36, 46, 9, 17, 40, 20, 10, 22)):
    ws.column_dimensions[col].width = w
ws.freeze_panes = "B2"
ws.auto_filter.ref = f"A1:I{last}"
ws.insert_rows(1)
n_closed = sum(1 for c in recs if c["open"] == "CLOSED")
both = sum(1 for c in recs if len(c["src"]) > 1)
ws["A1"] = (f"{len(recs)} places to eat or drink inside your outline that the guide does "
            f"not have. {both} appear in both Foursquare and Overture. {n_closed} are "
            f"flagged CLOSED and shaded - skip those. Decision: Add / Skip / Already have.")
ws["A1"].font = NOTE
ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)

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
rows2 = [(0 if in_poly(v["lat"], v["lon"], poly) else 1,
          miles(sq[0], sq[1], v["lat"], v["lon"]), v) for v in VENUES]
rows2.sort(key=lambda r: (r[0], r[1]))
for _, d, v in rows2:
    ws2.append(["", v["name"], v.get("type", ""), v.get("addr", ""), round(d, 2),
                "yes" if in_poly(v["lat"], v["lon"], poly) else "no",
                v.get("phone", ""), v.get("website", ""), ""])

last2 = ws2.max_row
dv2 = DataValidation(type="list", formula1='"Keep,Drop"', allow_blank=True)
ws2.add_data_validation(dv2); dv2.add(f"A2:A{last2}")
for col, w in zip("ABCDEFGHI", (13, 34, 13, 38, 22, 22, 17, 40, 22)):
    ws2.column_dimensions[col].width = w
ws2.freeze_panes = "B2"
ws2.auto_filter.ref = f"A1:I{last2}"
ws2.insert_rows(1)
ws2["A1"] = ("The 32 venues already on the guide. 20 are ~1 mile away in downtown Wilmington "
             "and fall outside your outline. Decision: Keep or Drop.")
ws2["A1"].font = NOTE
ws2.merge_cells(start_row=1, start_column=1, end_row=1, end_column=9)

# ---------------------------------------------------------------- How to fill in
ws3 = wb.create_sheet("How to fill this in")
for line in [
    ["How to fill in this workbook", ""],
    ["", ""],
    ["Purpose", "Decide what the guide should list. Nothing is applied automatically."],
    ["Candidates", "Places to eat or drink inside the outline you drew, that the guide does "
                   "not have. Food and drink only - this version drops the banks and salons."],
    ["Current", "The 32 venues already on the guide, with distance from the square."],
    ["Source", "Foursquare and/or Overture. Two independent datasets agreeing on a place is "
               "a good sign it exists and is trading."],
    ["Open?", "From Overture's operating_status: open, CLOSED (shaded), or unknown. Unknown "
              "means Overture had nothing to say - not that it's shut."],
    ["Decision", "Pick from the dropdown. Blank means undecided, and undecided is never "
                 "read as no."],
    ["Already have", "Use where the place IS on the guide under a different name - e.g. "
                     "El Diablo Burritos vs El Diablo Burritos Trolley Square."],
    ["Not verified", "Neither source confirms a place is trading. Check anything you plan "
                     "to add."],
]:
    ws3.append(line)
ws3.column_dimensions["A"].width = 22
ws3.column_dimensions["B"].width = 90
ws3["A1"].font = Font(bold=True, size=14)
for r in range(3, ws3.max_row + 1):
    ws3.cell(row=r, column=1).font = Font(bold=True)
    ws3.cell(row=r, column=2).alignment = WRAP

wb.save(OUT)
n_out = sum(1 for r in rows2 if not in_poly(r[2]["lat"], r[2]["lon"], poly))
print(f"wrote {OUT}")
print(f"  Candidates: {len(recs)}  (both sources: {both}, flagged CLOSED: {n_closed})")
print(f"  Current:    {len(rows2)}  (outside outline: {n_out})")
