#!/usr/bin/env python3
"""Pull Overture places for tools/target-area.json and write tools/overture-area.json.

Reads the public Overture bucket anonymously - no key, no account. Requires duckdb
on PATH (the project's copy lives in the scratch dir) and network access.

Release version and schema drift between releases: 2026-11-18.0 renamed the places
`categories` struct to `taxonomy` and added `basic_category` and `operating_status`.
Check columns with DESCRIBE before assuming a field still exists.
"""
import json, pathlib, subprocess, sys

REL = "2026-11-18.0"
ROOT = pathlib.Path(__file__).resolve().parent.parent
area = json.loads((ROOT / "tools/target-area.json").read_text())
b = area["bbox"]
sql = f"""
INSTALL httpfs; LOAD httpfs; SET threads TO 4;
COPY (
  SELECT names.primary AS name, basic_category AS basic, taxonomy.primary AS cat,
         operating_status AS status, round(confidence,2) AS conf, phones[1] AS phone,
         websites[1] AS website, round((bbox.ymin+bbox.ymax)/2,6) AS lat,
         round((bbox.xmin+bbox.xmax)/2,6) AS lon
  FROM read_parquet('s3://overturemaps-us-west-2/release/{REL}/theme=places/type=place/*.parquet')
  WHERE bbox.xmin <= {b['east']} AND bbox.xmax >= {b['west']}
    AND bbox.ymin <= {b['north']} AND bbox.ymax >= {b['south']}
) TO 'overture-box.csv' (HEADER);
"""

if __name__ == "__main__":
    subprocess.run(["duckdb", "-no-agent", "-c", sql], check=True, cwd=pathlib.Path.cwd())
    print("wrote overture-box.csv - then run the polygon filter to make overture-area.json")
