// Behaviour tests for the time-dependent filter row.
//
// Why this file exists: the Brunch chip has produced two real bugs, both of which
// shipped and were only caught by hand-written probes that were then thrown away.
//   1. a chip that survived a weekend -> weekday rollover, still filtering behind a
//      control the user could no longer see;
//   2. a chip whose count (9) disagreed with the list it produced (0), while the empty
//      state blamed the wrong thing ("no place here serves brunch today").
// Each is pinned below by a named test, so neither can come back silently.
//
// Expectations are computed from venues.json rather than hard-coded, so adding or
// removing a venue does not fail the suite -- only changing the rule does.

const { test, expect } = require('@playwright/test');
const data = require('../venues.json');

const VENUES = Array.isArray(data) ? data : data.venues;
const DOW = ['su', 'mo', 'tu', 'we', 'th', 'fr', 'sa'];

const dayMatch = (slot, dow) =>
  Boolean(slot && slot.days) &&
  slot.days.some(d => String(d).toLowerCase().slice(0, 2) === DOW[dow]);

const hhmm = t => { const [h, m] = String(t).split(':').map(Number); return h * 60 + m; };

// The site's happy-hour rule: today AND the current minute inside the window.
function expectedHappy(dow, mins) {
  return VENUES.filter(v => {
    const o = v.happyHour;
    if (!dayMatch(o, dow) || !o.start || !o.end) return false;
    const a = hhmm(o.start), b = hhmm(o.end);
    return b >= a ? (mins >= a && mins < b) : (mins >= a || mins < b);
  }).length;
}

// The site's brunch rule: the day alone. No time window, by design.
const expectedBrunch = dow => VENUES.filter(v => dayMatch(v.brunch, dow)).length;

const chip = (page, k) => page.locator(`#chips .chip[data-k="${k}"]`);
const chipCount = async (page, k) => Number(await chip(page, k).locator('.n').textContent());
const chipKeys = page => page.locator('#chips .chip').evaluateAll(els => els.map(e => e.dataset.k));

// Freeze the clock BEFORE navigating: the row is built at load, so a clock installed
// afterwards would test nothing.
//
// Wait on the CHIP ROW, not on cards: at some of the instants under test (e.g. 02:30
// on a Sunday) nothing is open, so the default "Open now" filter correctly yields zero
// cards and an empty state. The row is what this suite is about, and it is always built.
async function gotoFrozen(page, iso) {
  await page.clock.setFixedTime(new Date(iso));
  await page.goto('/index.html');
  await page.waitForFunction(() => document.querySelectorAll('#chips .chip').length > 0);
}

test.describe('the brunch chip appears only on Saturday and Sunday', () => {
  const cases = [
    { iso: '2026-12-12T17:00:00Z', shown: true, why: 'Sat 12:00 Wilmington' },
    { iso: '2026-12-13T14:00:00Z', shown: true, why: 'Sun 09:00 Wilmington' },
    { iso: '2026-12-09T17:00:00Z', shown: false, why: 'Wed 12:00 Wilmington' },
    { iso: '2026-12-11T17:00:00Z', shown: false, why: 'Fri 12:00 Wilmington' },
  ];
  for (const c of cases) {
    test(`${c.why} -> chip ${c.shown ? 'shown' : 'hidden'}`, async ({ page }) => {
      await gotoFrozen(page, c.iso);
      await expect(chip(page, 'brunch')).toHaveCount(c.shown ? 1 : 0);
    });
  }
});

test.describe('the day is the venue\'s, never the visitor\'s device', () => {
  // A phone in California on Saturday night is already Sunday in Wilmington, and
  // Sunday is what brunch means. A device-clock implementation fails this test.
  test.use({ timezoneId: 'America/Los_Angeles' });
  test('device says Saturday, Wilmington is Sunday -> chip shown', async ({ page }) => {
    await gotoFrozen(page, '2026-12-13T07:30:00Z'); // Sat 23:30 LA == Sun 02:30 Wilmington
    expect(await page.evaluate(() => new Date().toLocaleDateString('en-US', { weekday: 'short' }))).toBe('Sat');
    await expect(chip(page, 'brunch')).toHaveCount(1);
  });
});

test.describe('the reverse direction: device ahead of the venue', () => {
  // Saturday midnight in Auckland is still Friday evening in Wilmington, so the chip
  // must be HIDDEN even though the device clock says weekend.
  test.use({ timezoneId: 'Pacific/Auckland' });
  test('device says Saturday, Wilmington is Friday -> chip hidden', async ({ page }) => {
    await gotoFrozen(page, '2026-12-11T11:00:00Z'); // Sat 00:00 NZDT == Fri 06:00 Wilmington
    expect(await page.evaluate(() => new Date().toLocaleDateString('en-US', { weekday: 'short' }))).toBe('Sat');
    await expect(chip(page, 'brunch')).toHaveCount(0);
  });
});

test.describe('ordering', () => {
  test('on a weekend brunch leads happy hour; on a weekday brunch is absent', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Saturday
    const weekend = await chipKeys(page);
    expect(weekend).toContain('brunch');
    expect(weekend.indexOf('brunch')).toBeLessThan(weekend.indexOf('happy'));

    await gotoFrozen(page, '2026-12-09T17:00:00Z'); // Wednesday
    const weekday = await chipKeys(page);
    expect(weekday).not.toContain('brunch');
    expect(weekday.indexOf('open')).toBeLessThan(weekday.indexOf('happy'));
  });
});

test.describe('brunch is a day match, not a "right now" match', () => {
  // The whole point of the filter: Sunday 09:00 is before any brunch service starts,
  // and the answer must still be every place that does Sunday brunch.
  test('Sunday 09:00 lists every Sunday brunch place, open or not', async ({ page }) => {
    await gotoFrozen(page, '2026-12-13T14:00:00Z');
    const n = expectedBrunch(0); // Sunday
    expect(n).toBeGreaterThan(0);
    await expect(chip(page, 'brunch').locator('.n')).toHaveText(String(n));
    await chip(page, 'brunch').click();
    await expect(page.locator('#list .card')).toHaveCount(n);
    await expect(page.locator('#list .empty')).toHaveCount(0);
  });

  test('Saturday 15:30 is after brunch hours and still lists the Saturday places', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T20:30:00Z');
    const n = expectedBrunch(6); // Saturday
    await chip(page, 'brunch').click();
    await expect(page.locator('#list .card')).toHaveCount(n);
  });
});

test.describe('a chip\'s count always equals the list it produces', () => {
  // This is the bug that shipped: count said 9, the list said 0, because "Open now"
  // (on by default) was quietly narrowing it.
  for (const iso of ['2026-12-12T17:00:00Z', '2026-12-13T14:00:00Z', '2026-12-13T20:30:00Z']) {
    test(`at ${iso}`, async ({ page }) => {
      await gotoFrozen(page, iso);
      const n = await chipCount(page, 'brunch');
      expect(n).toBeGreaterThan(0);
      await chip(page, 'brunch').click();
      await expect(page.locator('#list .card')).toHaveCount(n);
    });
  }

  test('enabling brunch visibly drops Open now, so pressed chips match the list', async ({ page }) => {
    await gotoFrozen(page, '2026-12-13T14:00:00Z');
    await expect(chip(page, 'open')).toHaveAttribute('aria-pressed', 'true');
    await chip(page, 'brunch').click();
    await expect(chip(page, 'open')).toHaveAttribute('aria-pressed', 'false');
    await expect(chip(page, 'brunch')).toHaveAttribute('aria-pressed', 'true');
  });
});

test.describe('rollover', () => {
  // The first bug: the chip row is built at load and a per-second tick notices the day
  // change. The tick must compare against a stamp written by the builder -- if it
  // invents its own on first run, a rollover before that tick is swallowed.
  test('weekend -> weekday drops the chip AND clears its filter', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Saturday
    await chip(page, 'brunch').click();
    await expect(chip(page, 'brunch')).toHaveAttribute('aria-pressed', 'true');

    await page.clock.setFixedTime(new Date('2026-12-14T17:00:00Z')); // Monday
    await expect(chip(page, 'brunch')).toHaveCount(0); // chip gone

    // and the filter did not survive behind it (read the page's own state)
    const state = await page.evaluate(() => (typeof brunchNow === 'undefined' ? null : brunchNow));
    expect(state).toBe(false);
  });

  test('weekday -> weekend brings the chip in', async ({ page }) => {
    await gotoFrozen(page, '2026-12-11T17:00:00Z'); // Friday
    await expect(chip(page, 'brunch')).toHaveCount(0);
    await page.clock.setFixedTime(new Date('2026-12-12T17:00:00Z')); // Saturday
    await expect(chip(page, 'brunch')).toHaveCount(1);
  });
});

test.describe('happy hour is untouched by all of the above', () => {
  test('Wed 18:00 finds the happy-hour venues, with no brunch chip present', async ({ page }) => {
    await gotoFrozen(page, '2026-12-09T23:00:00Z'); // Wed 18:00 Wilmington
    await expect(chip(page, 'brunch')).toHaveCount(0);
    const n = expectedHappy(3, 18 * 60); // Wednesday
    expect(n).toBeGreaterThan(0);
    await expect(chip(page, 'happy').locator('.n')).toHaveText(String(n));
    await chip(page, 'happy').click();
    await expect(page.locator('#list .card')).toHaveCount(n);
  });
});

test.describe('the happy hour tag on a card is a "today" fact', () => {
  // A venue whose happy hour is Mo-Fr must not print "Happy hour 4pm-7pm" on a
  // Saturday. The tag carries only a time range and never days, so on a day with no
  // happy hour it reads as "available now" -- Grotto Pizza (Mo-Fr) was showing exactly
  // that on a weekend. The full days belong to the detail sheet, not the day's view.
  for (const c of [
    { iso: '2026-12-12T17:00:00Z', dow: 6, why: 'Sat 12:00' },
    { iso: '2026-12-13T17:00:00Z', dow: 0, why: 'Sun 12:00' },
    { iso: '2026-12-09T17:00:00Z', dow: 3, why: 'Wed 12:00' },
  ]) {
    test(`${c.why}: tagged on exactly the venues that do happy hour that day`, async ({ page }) => {
      await gotoFrozen(page, c.iso);
      await chip(page, 'open').click(); // drop the default filter so every card renders
      await expect(page.locator('#list .card')).toHaveCount(VENUES.length);

      const tagged = await page.locator('#list .card').evaluateAll(cards =>
        cards
          .filter(card => [...card.querySelectorAll('.ctags .tag')]
            .some(t => t.textContent.includes('Happy hour')))
          .map(card => card.dataset.id)
          .sort());

      const expected = VENUES.filter(v => dayMatch(v.happyHour, c.dow)).map(v => v.id).sort();
      expect(tagged).toEqual(expected);
    });
  }

  test('every happy hour and brunch row in the sheet names its days', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Saturday
    await chip(page, 'open').click();               // so every card is in the list

    const slots = VENUES.flatMap(v => [
      v.happyHour ? { id: v.id, label: 'Happy hour', days: v.happyHour.days } : null,
      v.brunch    ? { id: v.id, label: 'Brunch',     days: v.brunch.days    } : null,
    ].filter(Boolean));
    expect(slots.length, 'venues.json carries no happy hour or brunch at all').toBeGreaterThan(0);

    // A row that shows only a clock -- "Happy hour 4pm-7pm" with no days -- reads as if
    // it ran every day. That is the detail-view half of the bug the card had.
    const DAYNAME = /\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun|Every day)\b/;
    const checked = [];
    for (const s of slots) {
      await page.evaluate(id => openSheet(id), s.id); // the app's own entry point
      const rows = await page.locator('#sDefs > div').evaluateAll(divs =>
        divs.map(d => [d.querySelector('dt') ? d.querySelector('dt').textContent : '',
                       d.querySelector('dd') ? d.querySelector('dd').textContent : '']));
      const row = rows.find(([dt]) => dt === s.label);
      expect(row, `${s.id}: the sheet has no ${s.label} row`).toBeTruthy();
      expect(row[1], `${s.id} ${s.label} is "${row[1]}", which names no day, though venues.json says ${JSON.stringify(s.days)}`)
        .toMatch(DAYNAME);
      checked.push(`${s.id} ${s.label}`);
    }
    expect(checked.length).toBe(slots.length);
  });
});

