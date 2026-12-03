#!/usr/bin/env python3
"""
Pull EVERY OpenStreetMap tag for each venue, not just the hand-picked subset the site
currently uses.

Why: venues.json carries ~15 fields because we chose them by hand. OSM actually holds
far more per element -- dietary flags, accessibility, takeaway/delivery, smoking,
outdoor seating, reservation, brand, internet access. Re-pulling the full tag set is
free, legal (ODbL) and immediate, and it is the largest single gain in venue detail
available without scraping anything.

The `id` field in venues.json IS the OSM element id (`way/368338533`,
`node/3412035893`), so each venue can be looked up directly.

Writes tools/osm-tags.json: per-venue full tag maps, plus a coverage summary.
Never writes venues.json.

USAGE
    python3 tools/pull-osm-tags.py
    python3 tools/pull-osm-tags.py --out tools/osm-tags.json
"""

import argparse
import collections
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENUES = ROOT / "venues.json"
UA = "tsqwilmington-osm-audit/1.0 (+https://ohh88mcfly.github.io/tsqwilmington/)"
ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

# Tags the site already surfaces. Everything else OSM returns is new detail.
ALREADY_USED = {
    "name", "amenity", "cuisine", "opening_hours", "addr:housenumber", "addr:street",
    "phone", "contact:phone", "website", "contact:website",
}

# Tags worth promoting into the site, by what a visitor would use them for.
INTERESTING = [
    # food & drink
    "cuisine", "diet:vegetarian", "diet:vegan", "diet:gluten_free", "diet:halal",
    "diet:kosher", "brewery", "microbrewery", "craft", "real_ale",
    # practical
    "outdoor_seating", "wheelchair", "dog", "reservation", "takeaway", "delivery",
    "smoking", "internet_access", "internet_access:fee", "air_conditioning",
    # identity / contact
    "brand", "brand:wikidata", "operator", "email", "contact:email",
    "contact:instagram", "contact:facebook", "contact:twitter", "instagram",
    "facebook", "twitter", "opening_hours:kitchen", "happy_hours",
    # money
    "payment:cash", "payment:credit_cards", "payment:debit_cards", "payment:cards",
    "payment:apple_pay", "payment:google_pay", "charge", "currency",
    # capacity / setting
    "capacity", "rooms", "seats", "indoor_seating", "live_music", "music",
    "second_hand", "level", "entrance", "toilets", "toilets:wheelchair",
]


def fetch(tags_q):
    data = urllib.parse.urlencode({"data": tags_q}).encode()
    last = None
    for host in ENDPOINTS:
        try:
            req = urllib.request.Request(host, data=data,
                                         headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r), host
        except Exception as e:            # noqa: BLE001 - report and fall through
            last = f"{host} -> {type(e).__name__}: {str(e)[:70]}"
            print(f"  ! {last}")
    raise RuntimeError(f"all Overpass endpoints failed; last: {last}")


def main():
    ap = argparse.ArgumentParser(description="Pull every OSM tag per venue.")
    ap.add_argument("--out", default="tools/osm-tags.json")
    args = ap.parse_args()

    venues = json.loads(VENUES.read_text())
    by_type = {"node": [], "way": [], "relation": []}
    for v in venues:
        t, _, oid = v["id"].partition("/")
        by_type.setdefault(t, []).append(oid)

    parts = [f'{t}(id:{",".join(ids)});' for t, ids in by_type.items() if ids]
    q = "[out:json][timeout:90];\n(\n  " + "\n  ".join(parts) + "\n);\nout tags center;"
    print(f"asking Overpass for {sum(len(v) for v in by_type.values())} elements\n")

    j, host = fetch(q)
    print(f"ok via {host}\n")
    els = j.get("elements", [])

    found = {}
    for e in els:
        key = f'{e["type"]}/{e["id"]}'
        found[key] = e.get("tags", {})

    out = {"source": "OpenStreetMap via Overpass", "license": "ODbL",
           "endpoint": host, "venues": {}, "coverage": {}}
    new_tag_counts = collections.Counter()
    per_venue_new = []

    for v in venues:
        tags = found.get(v["id"])
        rec = {"name": v["name"], "id": v["id"],
               "found": tags is not None,
               "tags": tags or {}}
        if tags:
            extra = {k: val for k, val in tags.items() if k not in ALREADY_USED}
            rec["unused_tag_count"] = len(extra)
            for k in extra:
                new_tag_counts[k] += 1
            per_venue_new.append((len(extra), v["name"]))
        out["venues"][v["id"]] = rec

    out["coverage"] = {k: n for k, n in new_tag_counts.most_common()}
    dest = ROOT / args.out
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")

    got = sum(1 for r in out["venues"].values() if r["found"])
    print(f"matched {got}/{len(venues)} venues in OSM\n")
    print(f"{'tag':26} {'venues':>7}   {'promote?'}")
    print("-" * 58)
    for k, n in new_tag_counts.most_common(40):
        print(f"{k:26} {n:>7}   {'<- yes' if k in INTERESTING else ''}")
    print(f"\nwrote {dest}")
    print("\nNothing written to venues.json -- decide what to surface first.")


if __name__ == "__main__":
    sys.exit(main())
