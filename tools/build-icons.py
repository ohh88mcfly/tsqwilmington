#!/usr/bin/env python3
"""
Build the TSQ icon set.

Two marks, deliberately:
  * favicon / small  - the square motif (no type). "TSQ" collapses to mush at 16px;
    a square-within-a-square never does.
  * touch / large    - flat navy with TSQ, full-bleed. At 180px and up there is room
    for the letters, which is where the brand actually lands.

Touch icons are SQUARE with no corner radius on purpose: iOS and Android apply their
own mask, and pre-rounded corners get masked twice, showing pale wedges at each corner.

Renders with headless Chromium so the output is the real rasteriser, then packs
favicon.ico by hand (an ICO is just a header plus PNG payloads).
"""

import json, pathlib, struct, subprocess, sys, tempfile, shutil

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHROME = "/opt/hermes/tools/chromium-1248/chrome-linux64/chrome"
SCRATCH = pathlib.Path("/opt/data/profiles/webdev/cache/scratch/icons")
NAVY = "#1B3A5B"

# The square motif: no type, legible at any size.
D = ('<rect width="32" height="32" rx="7.5" fill="url(#g)"/>'
     '<rect x="6.5" y="6.5" width="19" height="19" rx="2.6" fill="none" stroke="#fff" stroke-width="2.1"/>'
     '<rect x="12.4" y="12.4" width="7.2" height="7.2" rx="1.4" fill="#fff"/>')

# Flat navy + TSQ. radius=0 for touch (the OS masks it), rounded for the web.
def F(radius):
    return (f'<rect width="32" height="32" rx="{radius}" fill="{NAVY}"/>'
            f'<text x="16" y="21.6" font-family="Helvetica,Arial,sans-serif" font-size="14" '
            f'font-weight="800" fill="#fff" text-anchor="middle" letter-spacing="-1.1">TSQ</text>')

DEFS = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#2A5480"/><stop offset="1" stop-color="#16304A"/>'
        '</linearGradient></defs>')

def svg(body, size):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" '
            f'viewBox="0 0 32 32">{DEFS}{body}</svg>')

def render(body, size, out):
    """Rasterise through real Chromium - transparent background, exact size."""
    html = ('<!doctype html><meta charset="utf-8">'
            '<style>html,body{margin:0;padding:0;background:transparent}'
            'svg{display:block}</style>' + svg(body, size))
    p = SCRATCH / f"_r{size}.html"
    p.write_text(html)
    subprocess.run([CHROME, "--headless", "--no-sandbox", "--disable-gpu", "--hide-scrollbars",
                    "--force-device-scale-factor=1",
                    "--default-background-color=00000000",
                    f"--window-size={size},{size}",
                    f"--screenshot={out}", f"file://{p}"],
                   capture_output=True, timeout=120)
    return out.exists() and out.stat().st_size > 0

def pack_ico(pngs, out):
    """ICO = 6-byte header, 16 bytes per entry, then the PNG payloads."""
    n = len(pngs)
    head = struct.pack("<HHH", 0, 1, n)
    entries, blobs, offset = b"", b"", 6 + 16 * n
    for size, data in pngs:
        w = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", w, w, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    out.write_bytes(head + entries + blobs)

def main():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    made = []

    # web favicon, vector - sharp at every size in modern browsers
    (ROOT / "icon.svg").write_text(svg(D, 32) + "\n")
    made.append("icon.svg")

    # .ico for tabs and legacy - the square motif
    ico = []
    for s in (16, 32, 48):
        f = SCRATCH / f"ico{s}.png"
        if render(D, s, f):
            ico.append((s, f.read_bytes()))
    if ico:
        pack_ico(ico, ROOT / "favicon.ico")
        made.append(f"favicon.ico ({len(ico)} sizes)")

    # touch icons - square, no radius (the OS masks it)
    for size, name in ((180, "apple-touch-icon.png"), (192, "icon-192.png"), (512, "icon-512.png")):
        f = ROOT / name
        if render(F(0), size, f):
            made.append(f"{name} ({f.stat().st_size} B)")

    # a rounded web PNG too, in case anything wants one
    if render(F(7.5), 512, ROOT / "icon-rounded.png"):
        made.append("icon-rounded.png")

    man = {
        "name": "TSQ - Eat & Drink Trolley Square",
        "short_name": "TSQ",
        "start_url": "./",          # relative, so Pages and tsqwilmington.com both work
        "display": "standalone",
        "background_color": "#FBFBFA",
        "theme_color": NAVY,
        "icons": [
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
        ],
    }
    (ROOT / "site.webmanifest").write_text(json.dumps(man, indent=1) + "\n")
    made.append("site.webmanifest")

    print("built:")
    for m in made:
        print("  ", m)
    shutil.rmtree(SCRATCH, ignore_errors=True)

if __name__ == "__main__":
    sys.exit(main())
