#!/usr/bin/env python3
"""
Does a freely-licensed photo of each venue exist? Ask Wikimedia Commons, which is
keyless and whose files are CC-BY-SA / public domain.

Honest framing: Commons coverage of individual restaurants is thin, and a nearby file
is usually a street-level frame rather than a portrait of the building. This classifies
each hit so the difference is visible rather than assumed.

Writes tools/commons-photos.json.
"""

import json, math, pathlib, re, sys, time, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
API = "https://commons.wikimedia.org/w/api.php"
UA = "tsqwilmington-photo-audit/1.0 (+https://ohh88mcfly.github.io/tsqwilmington/)"


def q(params):
    params = dict(params, format="json")
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.load(r)


def dist(a, b, c, d):
    return math.hypot((a - c) * 111320 * math.cos(math.radians(b)), (b - d) * 110540)


def classify(title, name):
    t = title.replace("File:", "").lower()
    core = re.sub(r"[^a-z0-9 ]", " ", name.lower()).strip()
    core = re.sub(r"\b(the|restaurant|bar|cafe|of|and)\b", " ", core)
    words = [w for w in core.split() if len(w) > 3]
    if "mapillary" in t:
        return "street-frame"
    if words and any(w in t for w in words):
        return "name-match"
    return "other"


def main():
    venues = json.loads((ROOT / "venues.json").read_text())
    out = {}
    for i, v in enumerate(venues, 1):
        try:
            d = q({"action": "query", "list": "geosearch", "gscoord": f"{v['lat']}|{v['lon']}",
                   "gsradius": 150, "gslimit": 50, "gsnamespace": 6})
            hits = d.get("query", {}).get("geosearch", [])
        except Exception as e:
            hits = []
            print(f"  ! {v['name']}: {type(e).__name__}")
        files = [{"title": h["title"], "dist": round(h["dist"]),
                  "kind": classify(h["title"], v["name"])} for h in hits[:12]]
        out[v["id"]] = {"name": v["name"], "files": files}
        best = [f for f in files if f["kind"] == "name-match"]
        tag = "NAME MATCH" if best else ("street frames" if files else "nothing")
        print(f"[{i:2}/{len(venues)}] {v['name'][:32]:34} {len(files):>3} files  {tag}")
        time.sleep(0.15)

    summary = {
        "source": "Wikimedia Commons geosearch, 150 m, namespace 6 (files)",
        "licence": "Commons files are CC-BY-SA / public domain; check each file page",
        "venues_checked": len(venues),
        "with_any_file": sum(1 for r in out.values() if r["files"]),
        "with_name_match": sum(1 for r in out.values() if any(f["kind"] == "name-match" for f in r["files"])),
        "with_street_frame_only": sum(1 for r in out.values()
                                      if r["files"] and all(f["kind"] == "street-frame" for f in r["files"])),
        "results": out,
    }
    (ROOT / "tools/commons-photos.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")

    print(f"\nany file within 150 m : {summary['with_any_file']}/{len(venues)}")
    print(f"a likely venue photo : {summary['with_name_match']}/{len(venues)}")
    print(f"street frames only   : {summary['with_street_frame_only']}/{len(venues)}")
    print("\nname matches, if any:")
    for r in out.values():
        for f in r["files"]:
            if f["kind"] == "name-match":
                print(f"  {r['name'][:30]:32} {f['dist']:>4} m  {f['title'][:60]}")


if __name__ == "__main__":
    sys.exit(main())
