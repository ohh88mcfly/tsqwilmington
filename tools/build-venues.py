#!/usr/bin/env python3
"""Build the guide's venues.json from the verified inputs.

Inputs (all in this repo, except the scratch extracts):
  tools/venue-list.json      the compiled 34 (who is in the guide)
  tools/venue-audit.json     per-venue open/closed/uncertain, dated, sourced
  cache/scratch/venue-records-batch*.json   first-party details per venue
  cache/scratch/venue-coords.json           geocoded lat/lon

Design rules, learned the hard way:
  * Only VERIFIED fields go in. The old file's happyHour/signature/note/band were
    sample data (every record carried "sample": true) - plausible details invented
    for a mock-up. They are NOT carried over.
  * An unknown field is OMITTED, never guessed. A wrong opening time is worse than
    no opening time, and the UI already has an "hours unknown" state.
  * Hours are converted to OSM syntax only when the source is unambiguous prose we
    can convert exactly. Anything vaguer stays out.
  * Every record carries where its data came from and when it was checked.
"""
import json, pathlib, re, sys

R = pathlib.Path(__file__).resolve().parent.parent
SC = pathlib.Path("/opt/data/profiles/webdev/cache/scratch")

# Approved for removal 2026-12-03. Gallucio's and Boston Market were on the live
# site and are closed; Holden's Speakeasy has no first-party trace at all and its
# listed address is a nail salon. The last two were would-be additions that closed.
REMOVED = {
    "Gallucio's": "closed 2025-08-26, under contract to be sold (Delaware Online)",
    "Boston Market": "closed; Yelp marks the store CLOSED and 2024-2026 footage shows it gutted. Chain down to ~16 stores nationally.",
    "Holden's Speakeasy": "no website, social, news or dated trace; listed address is a nail salon. Stephy confirmed removal.",
    "The Brandywine Restaurant": "closed 2025-08-24 as Brandywine Brasserie",
    "SIKAR Lounge of Wilmington": "only sign of life is a Dec 2025 liquor-licence application; never shown trading",
}

TYPE_RULES = [
    ("cafe", r"caf[eé]|coffee|espresso|smoothie|juice|bubble tea|breakfast"),
    ("bar", r"\bbar\b|pub|tap ?house|speakeasy|cocktail|saloon|brewery|beer"),
    ("fast_food", r"fast food|poke|hoagie|sandwich|takeout|take-out|deli|pizza slice"),
    ("restaurant", r"."),  # default
]

def to_type(cuisine, name):
    blob = f"{cuisine or ''} {name}".lower()
    for t, rx in TYPE_RULES:
        if re.search(rx, blob):
            return t
    return "restaurant"

def to_cuisines(cuisine):
    """A short lowercase tag list. Kept conservative - no inventing."""
    if not cuisine:
        return []
    blob = cuisine.lower()
    tags = []
    for tag, rx in [
        ("pizza", r"pizza"), ("italian", r"italian|toscana"), ("mexican", r"mexican|taco"),
        ("greek", r"greek"), ("chinese", r"chinese"), ("seafood", r"seafood|oyster"),
        ("diner", r"diner|luncheonette"), ("sandwiches", r"sandwich|hoagie|deli"),
        ("cafe", r"caf[eé]|coffee"), ("bar", r"\bbar\b|pub|saloon"), ("poke", r"poke"),
        ("smoothies", r"smoothie|juice"), ("american", r"american|charcoal"),
        ("irish", r"irish"), ("nutrition", r"nutrition"),
    ]:
        if re.search(rx, blob) and tag not in tags:
            tags.append(tag)
    return tags[:3]

def main():
    if not (R/"tools/venue-list.json").exists():
        sys.exit("missing tools/venue-list.json")
    listed = json.loads((R/"tools/venue-list.json").read_text())
    listed = listed.get("venues", listed) if isinstance(listed, dict) else listed
    audit = {v["name"]: v for v in json.loads((R/"tools/venue-audit.json").read_text())["venues"]}

    details = {}
    for b in "ABCD":
        p = SC/f"venue-records-batch{b}.json"
        if p.exists():
            for v in json.loads(p.read_text()).get("venues", []):
                details[v["name"]] = v
    coords = json.loads((SC/"venue-coords.json").read_text()) if (SC/"venue-coords.json").exists() else {}

    out, skipped, nohours = [], [], []
    for v in listed:
        name = v["name"] if isinstance(v, dict) else v
        if name in REMOVED:
            skipped.append((name, REMOVED[name])); continue
        a = audit.get(name, {})
        if a.get("status") == "closed":
            skipped.append((name, a.get("evidence","")[:90])); continue
        d = details.get(name, {})
        c = coords.get(name, {})
        # coords: prefer geocoded record; fall back to the compiled list's own figure
        lat = c.get("lat") or (v.get("lat") if isinstance(v, dict) else None)
        lon = c.get("lon") or (v.get("lon") if isinstance(v, dict) else None)
        if lat is None or lon is None:
            print(f"  !! no coordinates: {name}")
        cuis = d.get("cuisine") or (v.get("cuisine") if isinstance(v, dict) else None)
        rec = {
            "id": "tsq/" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"),
            "name": name,
            "type": to_type(cuis, name),
            "cuisines": to_cuisines(cuis),
            "addr": d.get("address") or (v.get("addr") if isinstance(v, dict) else None),
            "website": d.get("website"),
            "phone": d.get("phone") or (v.get("phone") if isinstance(v, dict) else None),
            "lat": lat, "lon": lon,
            "source": d.get("notes", "")[:200] or "compiled from Foursquare OS Places + Overture Maps",
            "status": a.get("status", "unknown"),
            "statusNote": f'{a.get("status","unknown")} — checked 2026-12-03',
            "statusSource": a.get("source_url"),
            "sample": False,
        }
        # Hours are prose-only for now: the delegates returned hours as human
        # sentences, and no converter has been written yet. A wrong opening time
        # is worse than none, so they are carried verbatim and labelled.
        oh = None
        if oh:
            rec["hours"] = oh
        else:
            nohours.append(name)
            if d.get("hours"):
                rec["note"] = "Hours (from the venue\u2019s own site, not yet machine-converted): " + d["hours"]
        rec = {k: val for k, val in rec.items() if val not in (None, "", [])}
        wanted = ("addr", "website", "phone", "lat", "lon", "cuisines", "hours")
        rec["m"] = round(100 * (1 + sum(1 for k in wanted if rec.get(k))) / (1 + len(wanted)))
        out.append(rec)

    out.sort(key=lambda r: r["name"].lower())
    (R/"venues.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote venues.json: {len(out)} venues")
    print(f"removed {len(skipped)}:")
    for n, why in skipped:
        print(f"   - {n}: {why}")
    print(f"hours not machine-convertible (kept as labelled prose): {len(nohours)}")

if __name__ == "__main__":
    main()
