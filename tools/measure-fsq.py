#!/usr/bin/env python3
"""
Measure Foursquare OS Places (FSQ) coverage against venues.json.

FSQ OS Places is the Permissive/Apache-2.0 POI dataset; since 2026 it is gated on
HuggingFace (release/dt=YYYY-MM-DD/places/parquet/places_NNNNNN.parquet, 100 files,
~12 GB globally). DuckDB can read those remote parquet files over HTTPS with range
requests, so only the row groups matching the bbox are fetched - the whole scan for
one neighbourhood takes seconds, not the 12 GB download you would fear.

Needs HF_TOKEN in the environment (gated dataset; account must have accepted terms):
    . /opt/data/profiles/webdev/secrets/hf.env

USAGE
    python3 tools/measure-fsq.py                 # latest release, venues.json bbox
    python3 tools/measure-fsq.py --dt 2026-11-17
"""

import argparse, collections, json, math, os, pathlib, re, subprocess, sys, unicodedata

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRATCH = pathlib.Path("/opt/data/profiles/webdev/cache/scratch")
HF = "https://huggingface.co/datasets/foursquare/fsq-os-places"
API = "https://huggingface.co/api/datasets/foursquare/fsq-os-places/tree/main"


def api(path, tok):
    import urllib.request
    r = urllib.request.Request(f"{API}/{path}", headers={"Authorization": f"Bearer {tok}"})
    with urllib.request.urlopen(r, timeout=60) as f:
        return json.load(f)


def norm(s):
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = re.sub(r"\b(restaurant|bar|the|of|and|inc|llc|grill|kitchen)\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def dist(a, b, c, d):
    return math.hypot((a - c) * 111320 * math.cos(math.radians(b)), (b - d) * 110540)


def in_poly(lat, lon, poly):
    """Ray casting. Used to drop places that fall in the outlined box but outside the
    drawn shape, so the report matches what Stephy actually drew."""
    if lat is None or lon is None:
        return False
    hit = False
    for i in range(len(poly)):
        y1, x1 = poly[i]; y2, x2 = poly[(i + 1) % len(poly)]
        if (y1 > lat) != (y2 > lat):
            if lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
                hit = not hit
    return hit


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dt", default=None, help="release date, e.g. 2026-11-17")
    ap.add_argument("--out", default="tools/fsq-measure.json")
    ap.add_argument("--area", default=None,
                    help="JSON from the outline tool; clusters on its bbox and reports "
                         "venues inside its polygon")
    args = ap.parse_args()

    tok = os.environ.get("HF_TOKEN")
    if not tok:
        sys.exit("HF_TOKEN not set - source /opt/data/profiles/webdev/secrets/hf.env first")

    dt = args.dt
    if not dt:
        rels = sorted(e["path"] for e in api("release", tok) if e.get("type") == "directory")
        dt = rels[-1].split("dt=")[-1]
    print(f"release: {dt}")

    venues = json.loads((ROOT / "venues.json").read_text())
    # bbox from the venue data itself, with a small margin - unless an outlined area
    # was given, in which case its own bbox is the query window.
    poly = None
    if args.area:
        area = json.loads((ROOT / args.area).read_text())
        poly = area["polygon"]
        bb = area["bbox"]
        s, n, w, e_ = bb["south"], bb["north"], bb["west"], bb["east"]
        print(f"area: {area.get('area','(unnamed)')}  {len(poly)} corners")
    else:
        lats = [v["lat"] for v in venues]; lons = [v["lon"] for v in venues]
        s, n, w, e_ = min(lats) - .005, max(lats) + .005, min(lons) - .005, max(lons) + .005
    print(f"bbox: {s:.4f},{w:.4f} .. {n:.4f},{e_:.4f}")

    files = [x["path"] for x in api(f"release/dt={dt}/places/parquet", tok) if x["path"].endswith(".parquet")]
    print(f"{len(files)} part files")
    urls = ",\n    ".join(f"'{HF}/resolve/main/{p}'" for p in files)

    SCRATCH.mkdir(parents=True, exist_ok=True)
    sql = f"""INSTALL httpfs; LOAD httpfs;
CREATE OR REPLACE SECRET hf (TYPE HTTP, EXTRA_HTTP_HEADERS MAP {{'Authorization': 'Bearer {tok}'}});
COPY (SELECT * FROM read_parquet([{urls}])
      WHERE latitude BETWEEN {s} AND {n} AND longitude BETWEEN {w} AND {e_})
TO '{SCRATCH}/fsq-box.ndjson' (FORMAT JSON);"""
    (SCRATCH / "fsq-run.sql").write_text(sql)
    r = subprocess.run([str(SCRATCH / "duckdb"), "-no-agent", "-c", ".read fsq-run.sql"],
                       cwd=SCRATCH, capture_output=True, text=True, timeout=3600)
    if r.returncode:
        sys.exit(f"duckdb failed:\n{r.stderr[-1200:]}")

    rows = [json.loads(l) for l in (SCRATCH / "fsq-box.ndjson").read_text().splitlines() if l.strip()]
    print(f"FSQ rows in bbox: {len(rows)}")

    idx = collections.defaultdict(list)
    for f in rows:
        idx[norm(f.get("name"))].append(f)

    matched = []
    for v in venues:
        nv = norm(v["name"]); cands = list(idx.get(nv, []))
        if not cands:
            for k, os_ in idx.items():
                if k and (k.startswith(nv) or nv.startswith(k)) and abs(len(k) - len(nv)) <= 6:
                    cands += os_
        if not cands:
            continue
        o = min(cands, key=lambda o: dist(v["lon"], v["lat"], o["longitude"] or 0, o["latitude"] or 0))
        d = dist(v["lon"], v["lat"], o["longitude"] or 0, o["latitude"] or 0)
        if d <= 250:
            matched.append((v, o, d))

    # Places inside the drawn shape that did not match a known venue: the coverage
    # gaps. Matching here is the same name+250m heuristic, so these are CANDIDATES to
    # review by hand, not confirmed missing venues - a chain trading under a different
    # FSQ name lands here too.
    inside_rows = [f for f in rows if in_poly(f.get("latitude"), f.get("longitude"), poly)] if poly else []
    matched_ids = {id(o) for _, o, _ in matched}
    unmatched_inside = []
    for f in inside_rows:
        if id(f) in matched_ids:
            continue
        nearest = min((dist(v["lon"], v["lat"], f.get("longitude") or 0, f.get("latitude") or 0)
                       for v in venues), default=0)
        unmatched_inside.append({"fsq": f.get("name"), "categories": f.get("fsq_category_labels"),
                                 "m": round(nearest), "tel": f.get("tel"), "website": f.get("website")})
    unmatched_inside.sort(key=lambda r: r["m"])
    if poly:
        print(f"FSQ places inside the drawn shape: {len(inside_rows)}")
        print(f"  of which unmatched to a known venue: {len(unmatched_inside)}")

    FIELDS = ["tel", "website", "email", "instagram", "facebook_id", "twitter",
              "fsq_category_labels", "date_closed", "address"]
    cover = {k: sum(1 for _, o, _ in matched if o.get(k)) for k in FIELDS}
    summary = {
        "release": dt, "fsq_rows_in_bbox": len(rows), "area": args.area,
        "fsq_inside_polygon": len(inside_rows), "unmatched_inside": unmatched_inside,
        "venues_total": len(venues), "venues_matched": len(matched),
        "coverage": cover,
        "coverage_pct": {k: round(100 * c / max(len(matched), 1)) for k, c in cover.items()},
        "matched": [{"venue": v["name"], "fsq": o.get("name"), "m": round(d),
                     "categories": o.get("fsq_category_labels"),
                     "instagram": o.get("instagram"), "twitter": o.get("twitter"),
                     "date_closed": o.get("date_closed")} for v, o, d in matched],
        "unmatched": [v["name"] for v in venues
                      if v["name"] not in {m[0]["name"] for m in matched}],
        "LICENCE": "FSQ OS Places: Apache 2.0 (attribution required if redistributed)",
    }
    (ROOT / args.out).write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")

    # A quarterly review only works if the run says what CHANGED. Keep one snapshot per
    # release so the next run diffs against it instead of re-reading 23 rows by eye.
    hist = ROOT / "tools/fsq-history"
    # One snapshot per release AND per area. The area belongs in the filename: a run
    # against a drawn outline queries a different bbox, so writing it to the same file
    # makes the next diff compare two different places and report the difference as
    # venues appearing or closing.
    slug = ""
    if args.area:
        slug = "-" + re.sub(r"[^a-z0-9]+", "-", pathlib.Path(args.area).stem.lower()).strip("-")
    hist.mkdir(parents=True, exist_ok=True)
    snap = hist / f"{dt}{slug}.json"
    # Diff only against snapshots from the same area - comparing a drawn-outline run to
    # a venues-bbox run reports the bbox change as venues lost.
    prev = [f for f in sorted(hist.glob(f"????-??-??{slug}.json")) if f.name != snap.name]
    before = json.loads(prev[-1].read_text()) if prev else None
    if before:
        print(f"\n=== CHANGES since {before['release']} ===")
        b = {m["venue"]: m for m in before["matched"]}
        a = {m["venue"]: m for m in summary["matched"]}
        new_v = sorted(set(a) - set(b)); gone = sorted(set(b) - set(a))
        if new_v: print(f"  NEW in FSQ ({len(new_v)}): " + ", ".join(new_v))
        if gone:  print(f"  LOST from FSQ ({len(gone)}): " + ", ".join(gone))
        changes = 0
        for name in sorted(set(a) & set(b)):
            for f in ("categories", "instagram", "twitter", "date_closed"):
                if a[name][f] != b[name][f]:
                    print(f"  {name}: {f} {b[name][f]!r} -> {a[name][f]!r}")
                    changes += 1
        if not (new_v or gone or changes):
            print("  nothing changed")
        flagged = [n for n, m in a.items() if m.get("date_closed")]
        if flagged:
            print(f"  review closures: {', '.join(flagged)}")
    else:
        print("\n  first snapshot - no previous release to diff against")

    print(f"\nmatched {len(matched)}/{len(venues)}")
    for k in FIELDS:
        print(f"  {k:22} {cover[k]:>3}/{len(matched)}  {summary['coverage_pct'][k]:>3}%")
    snap.write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
    print(f"\nwrote {ROOT/args.out}")
    print(f"snapshot {snap.relative_to(ROOT)}  ({len(prev)+1} release(s) on file)")


if __name__ == "__main__":
    main()
