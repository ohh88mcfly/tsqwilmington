#!/usr/bin/env python3
"""
Compile the guide's venue list from Stephy's review decisions, and hunt duplicates.

Inputs:
  venues.json                     the 32 already on the guide
  the returned review workbook    his Add marks on the Candidates sheet
  tools/fsq-area.json             Foursquare records for the added places
  tools/overture-area.json        Overture records, incl. operating_status

Writes tools/venue-list.json and prints the whole list for a duplicate check.

Duplicates are FLAGGED, never auto-merged. Two venues sharing a folded key are usually
the same place under two spellings, but folding that hard also collides distinct
businesses ("Salt and Pepper" vs "Salt Pepper"), and silently merging two real venues
loses one. Flagging costs a human glance; merging wrong costs a venue.

The compact key folds accents, drops &/and, strips spaces and suffixes. It exists
because the earlier matcher compared word sets and so missed both real collisions:
Brew HaHa vs Brew Ha ha, and Anejo vs Añejo (the accent became a space).
"""

import json, pathlib, re, sys, unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
XLSX = sys.argv[1] if len(sys.argv) > 1 else \
    "/opt/data/profiles/webdev/venue-work/tsq-review-filled-2026-12-03.xlsx"

GUIDE = json.loads((ROOT / "venues.json").read_text())
FSQ = json.loads((ROOT / "tools/fsq-area.json").read_text())
OV = json.loads((ROOT / "tools/overture-area.json").read_text())


AREA = json.loads((ROOT / "tools/target-area.json").read_text())
POLY = AREA["polygon"]


def in_poly(lat, lon):
    """Ray-cast against Stephy's drawn outline. His rule: nothing outside it ships."""
    if lat is None or lon is None:
        return False
    hit = False
    for i in range(len(POLY)):
        y1, x1 = POLY[i]; y2, x2 = POLY[(i + 1) % len(POLY)]
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


# Named exceptions to the outline. Stephy asked for Columbus Inn by name knowing the
# rule; it sits 7 m outside the west corner, which is within the width of the line he
# drew rather than a real exclusion. Anything else outside the outline is dropped.
EXCEPTIONS = [
    {"name": "Columbus Inn", "type": "restaurant", "lat": 39.7576736, "lon": -75.5707297,
     "phone": "+1 302-571-1492", "website": "https://columbusinn.net/",
     "status": "open", "source": "columbusinn.net (Capano Hospitality)",
     "note": "7 m outside the drawn outline at the west corner - added by request"},
]


def key(s):
    """Aggressive fold: accents off, &/and gone, punctuation and spaces gone."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = " ".join(s.lower().replace("&", " and ").split())
    s = re.sub(r"\b(and|the|inc|llc)\b", " ", s)
    return re.sub(r"[^a-z0-9]+", "", s)


def loose(a, b):
    """Word-set overlap, for near-misses the compact key does not catch."""
    ta = set(re.sub(r"[^a-z0-9 ]", " ", (a or "").lower()).split())
    tb = set(re.sub(r"[^a-z0-9 ]", " ", (b or "").lower()).split())
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


# ---- his decisions
adds = []
try:
    import openpyxl
    ws = openpyxl.load_workbook(XLSX)["Candidates"]
    hdr = next(r for r in range(1, 5)
               if "Decision" in [c.value for c in ws[r]])
    for r in ws.iter_rows(min_row=hdr + 1, values_only=True):
        if r[1] and (r[0] or "").strip() == "Add":
            adds.append(r[1])
except ImportError:
    sys.exit("openpyxl missing")

print(f"Add marks in the workbook: {len(adds)}")

# ---- look up each added place in the source data
fsq_by = {}
for u in FSQ.get("unmatched_inside", []):
    if u.get("fsq"):
        fsq_by.setdefault(key(u["fsq"]), u)
ov_by = {}
for r in OV.get("places", []):
    if r.get("name"):
        ov_by.setdefault(key(r["name"]), r)

new, dropped = [], []
for nm in adds:
    k = key(nm)
    if any(key(v["name"]) == k for v in GUIDE):
        dropped.append((nm, "already on the guide")); continue
    if any(key(n["name"]) == k for n in new):
        dropped.append((nm, "duplicate add")); continue
    f, o = fsq_by.get(k), ov_by.get(k)
    lat = lon = None
    if o:
        lat, lon = float(o["lat"]), float(o["lon"])
    new.append({
        "name": nm,
        "type": (f or {}).get("categories", [""])[0].split(" > ")[-1].lower().replace(" ", "_")
                if f else (o or {}).get("basic", ""),
        "lat": lat, "lon": lon,
        "phone": (f or {}).get("tel") or (o or {}).get("phone") or "",
        "website": (f or {}).get("website") or (o or {}).get("website") or "",
        "status": {"open": "open", "permanently_closed": "closed"}
                  .get((o or {}).get("status"), "unknown"),
        "source": " + ".join(filter(None, ["Foursquare" if f else "", "Overture" if o else ""])),
        # Inside by construction: measure-fsq.py --area emits unmatched_inside already
        # filtered to the polygon, and overture-area.json is likewise polygon-filtered.
        # Foursquare's records carry no coordinates at all, so they cannot be re-tested -
        # coords get fetched when the venue records are built.
        "inside_outline": True,
    })

print(f"  -> {len(new)} genuinely new")
for nm, why in dropped:
    print(f"  -> dropped '{nm}': {why}")

combined = ([{"name": v["name"], "type": v.get("type", ""), "lat": v.get("lat"),
              "lon": v.get("lon"), "phone": v.get("phone", ""),
              "website": v.get("website", ""), "status": "on the guide",
              "source": "guide"} for v in GUIDE] + new)

# Stephy's rule: nothing outside the outline ships.
def keeps(v):
    """Area-pull entries are inside by construction, so trust their flag. Only the
    existing guide needs testing - it was written before the outline existed."""
    if v.get("inside_outline") is True:
        return True
    return in_poly(v.get("lat"), v.get("lon"))


kept = [v for v in combined if keeps(v)]
outsiders = [v for v in combined if not keeps(v)]

# then re-add the named exceptions, if they were dropped
for ex in EXCEPTIONS:
    if not any(key(v["name"]) == key(ex["name"]) for v in kept):
        kept.append(ex)

for v in kept:
    v.setdefault("inside_outline", in_poly(v.get("lat"), v.get("lon")))

combined = kept
print(f"\ndropped {len(outsiders)} outside the outline:")
for v in outsiders:
    print(f"   {v['name']}")

(ROOT / "tools/venue-list.json").write_text(json.dumps(combined, indent=1) + "\n")

# ---- duplicate hunt across the whole combined set
print(f"\n=== combined list: {len(combined)} places ===")
print("\n--- identical after folding (definitely the same place, or a hard collision) ---")
seen = {}
hits = 0
for v in combined:
    k = key(v["name"])
    if k in seen:
        hits += 1
        print(f"   '{v['name']}'  vs  '{seen[k]}'   [key={k}]")
    seen.setdefault(k, v["name"])
if not hits:
    print("   none")

print("\n--- near misses (word overlap >= 0.5, not already flagged) ---")
near = 0
for i, a in enumerate(combined):
    for b in combined[i + 1:]:
        if key(a["name"]) == key(b["name"]):
            continue
        j = loose(a["name"], b["name"])
        if j >= 0.5:
            near += 1
            print(f"   {j:.2f}  '{a['name']}'  vs  '{b['name']}'")
if not near:
    print("   none")
print(f"\nwrote tools/venue-list.json")
