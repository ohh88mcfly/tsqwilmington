# tsqwilmington-quiet

**UI variant — "quiet modern product."** A second direction for `tsqwilmington.com`,
kept beside the baseline (`/opt/data/tsqwilmington/`) rather than replacing it.

Same data as the baseline. This variant also carries the newer work — the header
logo and the hours / happy-hour / brunch / Instagram features. See `DESIGN-BRIEF.md`
in `/opt/data/tsqwilmington/` for the full state and the deferred data pass.

## The world

The Linear/Things register: near-monochrome, precise, restrained. Modern means
**confident and quiet**, not gradient-and-glass. Every tell from the `impeccable`
craft-floor ban list is absent:

- no eyebrow/kicker labels · no gradient text · no glass/blur as decoration
- no uniform card grid — the list is **rows on hairlines**, not cards
- no emoji icons · no one-sided accent bars · no soft-shadowed stand-in rectangles

## Features

- **List / map / events** over one set of places — `#list`, `#map` and `#events`
  (deep-links work). The events view is a weekly schedule grouped by day.
- Detail sheet: **hours** (today + full week), **happy hour** and **brunch** when
  the record has them, **Instagram** link, address, phone, site, Google Maps,
  directions, mini-map. No "Source" row and no data-confidence panel.
- List rows carry compact **Happy hour / Brunch** tags when present.
- Open/closed is judged on **America/New_York**, not the visitor's clock.
- **Header logo** — TSQ monogram badge with an inset square motif ("Trolley
  Square"); links back to the list. Favicon matches.
- Footer: required ODbL attribution + "hours judged on Wilmington time".

## What changed vs. the baseline

| | baseline | this variant |
|---|---|---|
| Type | system sans + Georgia serif | **Instrument Sans**, self-hosted variable (OFL), 400–700 |
| Palette | warm paper + red accent | near-monochrome warm-neutral + **navy `#1B3A5B`** brand + **one green** for "open" |
| List | white cards, shadowed | **rows on hairlines**, no card container |
| Status | pill badge | dot + text |
| Map pins | teardrop pins | **small centered dots** |
| Depth | shadow on cards | hairlines only |
| Motion | `.26s` default ease | one authored moment — sheet at `.42s` expo-out, honours `prefers-reduced-motion` |
| Browser surfaces | defaults | `::selection`, `caret-color`, scrollbars, focus ring, `tabular-nums` themed |

## Verified

Contrast computed, not eyeballed (WCAG relative-luminance):

| colour | on bg | use |
|---|---|---|
| ink `#141418` | 17.7:1 | body |
| ink-2 `#585862` | 6.8:1 | secondary text |
| open `#176E43` | 6.1:1 | status |
| warm `#7A4E1E` | 6.9:1 | "Try" note |
| ink-3 `#9A9AA3` | 2.7:1 | **decoration only** — dots, icons; never text |

Lighthouse, mobile preset:

| | list | map |
|---|---|---|
| Performance | 100 | 84–90 |
| Accessibility | 100 | 100 |
| Best practices | 100 | 96 |
| SEO | 100 | 100 |

The map's range is the third-party Esri tile, not the app.

Remaining failures are unminified self-hosted Leaflet and the third-party tile —
not the design.

## Files

```
index.html          the app (baseline JS, new stylesheet)
venues.json         same 32 records
vendor/fonts/       Instrument Sans, self-hosted woff2 (OFL) + fonts.css
vendor/leaflet.*    Leaflet 1.9.4 (BSD-2-Clause)
preview-phone.png   phone — list
preview-sheet.png   phone — detail sheet
preview-map.png     phone — map
preview-header-logo.png    the TSQ badge in the header
```

Screenshots are for reference and are not needed in a deploy.

## Run

```bash
cd /opt/data/tsqwilmington-quiet && python3 -m http.server 8081
```

## Licence

Place data © OpenStreetMap contributors, ODbL. Instrument Sans © The Instrument
Sans Project Authors, SIL OFL. Leaflet BSD-2-Clause. Basemap tiles © Esri.
