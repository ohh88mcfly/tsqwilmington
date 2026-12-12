# Style versions — tsqwilmington

Both files are complete copies of the page. `index.html` (repo root) is whatever
version is currently live.

## v2 — current (`index.html`, copied from `tweak-1.html`)
Boxed card treatment. Kept the v1 palette exactly: same `--brand` navy,
same `--open` green, same `--warm` note.

- `--bg` `#FBFBFA` -> `#F3F4F0`  (warm grey, gives white cards something to sit on)
- `--line` `#E9E9EC` -> `#E2E3DD`  (stronger, so borders read)
- `.card`: border-bottom hairline -> 1px border + 12px radius + 9px vertical gaps + faint shadow
- `.chip`: tinted `#F3F3F5` -> white surface with a real border

## v1 — previous (`variants/v1.html`)
Flush rows separated by a single bottom hairline, near-white page (`#FBFBFA`),
chips tinted with no border.

## Reverting
    cp variants/v1.html index.html

That is the whole revert — no build step, no other files involved.
