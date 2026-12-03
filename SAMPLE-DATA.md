# SAMPLE DATA — placeholders, not real

The `happyHour`, `brunch`, `events`, `instagram`, `untappd`, `patio` and
`reservations` fields are **sample values**, added only to show the look and feel of
the UI. **None of it is researched or verified.**

- **`instagram`** — derived from the venue name (slugged); chains use the national
  handle. **Most of these handles probably do not exist as written.**
- **`happyHour` / `brunch`** — plausible shapes, not real times. No public dataset
  carries them (not OpenStreetMap, not Google Places, not Yelp Fusion).
- **`events`** — invented listings (trivia, karaoke, live music). Not real.
- **`rating`** — **removed.** Invented scores were showing as if they were real, so
  the field is gone from the data and the UI now links to Google instead: "View
  ratings on Google", built from the name and address at render time (`gmapsUrl()`),
  which is the same URL as the directions link. Nothing about ratings is stored.
- **`untappd`** — an Untappd **search** URL built from the venue name, not the
  venue's own page. Untappd venue URLs need the real numeric id (`/v/<slug>/<id>`),
  which does not exist until the data pass.
- **`patio`** — `yes` / `sidewalk` / `no`, invented. **Not currently surfaced** in the
  UI (outdoor seating was skipped for now), but the values are in the data so the row
  and filter can be restored in one line. **Absent means "not recorded"**, not "no".
- **`reservations`** — `walkin` / `books`, invented, and `reservationUrl` is a
  **Resy city search**, not the venue's own booking page. OpenTable blocks automated
  requests (HTTP 000), so it was not used.
- **`photo`** — optional, and **empty for every venue right now**. Where a photo
  exists the sheet shows it as a 16:9 banner capped at 200px; where it doesn't, a
  **"Venue photo — to add"** placeholder band shows instead (controlled by
  `PHOTO_PLACEHOLDER` at the top of `index.html` — set it to `false` to hide the
  placeholder once photos exist). Photos must be ones **you own or have permission to
  use** — see the sourcing note in `DESIGN-BRIEF.md`. Do not substitute stock images:
  a generic photo standing in for a named venue is a lie.
- Every record carries **`"sample": true`** to mark this in the data itself.

Replace all of it in the data pass — see `../tsqwilmington/DESIGN-BRIEF.md`.

## Counts

| field | records |
|---|---|
| `happyHour` | 14 |
| `brunch` | 16 |
| `events` | 8 (12 listings) |
| `instagram` | 32 |
| `untappd` | 5 (bars) |
| `patio` | 28 (4 unset = not recorded) |
| `reservations` | 32 |
| `photo` | 0 (optional — none sourced yet) |

## Shapes

```json
"happyHour": { "days": ["mo","tu","we","th","fr"], "start": "16:00", "end": "18:00", "deal": "Half-price drafts" }
"brunch":    { "days": ["sa","su"], "start": "10:00", "end": "14:00" }
"events":    [ { "title": "Trivia night", "days": ["we"], "start": "19:00", "end": "21:00", "note": "Teams of up to six" } ]
"instagram": "handle-or-url"
"untappd":   "https://untappd.com/…"
"patio":     "yes" | "sidewalk" | "no"
"reservations": "walkin" | "books"
"reservationUrl": "https://…"
"photo":     "photos/venue.jpg"   (optional — omit when there is none)
```

`days` uses the OSM codes `mo tu we th fr sa su`. `start`/`end` are 24-hour
`HH:MM`; `end` may be later than `start` to mean past midnight. `start`/`end`
are optional on an event — `title` and `days` are what it needs.
