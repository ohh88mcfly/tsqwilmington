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
// The dot on a chip is an availability light: green means there is something under
// that filter NOW, grey means there is not. It is not a pressed indicator -- pressing
// "Happy hour" on a Saturday, when no venue has one, must leave the dot grey while the
// fill still shows the chip is pressed. The three instants below put the light in each
// state it can take: everything available (Sat noon), nothing open at all (Sat 9am),
// and a weekday happy hour running (Wed 6pm).
test.describe('the chip dot reports availability, not the pressed state', () => {
  // What the light should say, read from the app's OWN predicates -- the same ones the
  // filter and the count use, so the test cannot drift away from the rule.
  const available = (page, k) => page.evaluate(k => ({
    open:   () => ALL.some(v => statusOf(v.hours).open === true),
    happy:  () => ALL.some(inHappyHour),
    brunch: () => ALL.some(v => slotRunning(v.brunch)),
    events: () => ALL.some(hasEventsToday),
    late:   () => ALL.some(v => statusOf(v.hours).latest >= 22 * 60),
  })[k](), k);

  const dots = page => page.evaluate(() => [...document.querySelectorAll('#chips .chip')]
    .filter(c => c.querySelector('.led'))
    .map(c => {
      const led = c.querySelector('.led'), n = c.querySelector('.n');
      return { k: c.dataset.k,
               on: led.classList.contains('on'),
               bg: getComputedStyle(led).backgroundColor,
               chipBg: getComputedStyle(c).backgroundColor,
               pressed: c.getAttribute('aria-pressed') === 'true',
               n: n ? Number(n.textContent) : null };
    }));

  const rgb = s => s.match(/\d+/g).slice(0, 3).map(Number);
  const lum = ([r, g, b]) => {
    const f = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const ratio = (a, b) => {
    const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
    return (hi + 0.05) / (lo + 0.05);
  };

  const INSTANTS = [
    { iso: '2026-12-12T17:00:00Z', why: 'Sat 12:00, happy hour exists nowhere' },
    { iso: '2026-12-13T09:00:00Z', why: 'Sun 04:00, every venue is closed' },
    { iso: '2026-12-16T23:00:00Z', why: 'Wed 18:00, a happy hour is running' },
  ];

  for (const t of INSTANTS) {
    test(`every dotted chip agrees with its own filter (${t.why})`, async ({ page }) => {
      await gotoFrozen(page, t.iso);
      const seen = await dots(page);
      expect(seen.length, 'no chip carries a dot any more').toBeGreaterThan(0);
      for (const d of seen) {
        const want = await available(page, d.k);
        expect(d.on, `${t.why}: the ${d.k} dot is ${d.on ? 'green' : 'grey'}, availability is ${want}`)
          .toBe(want);
        // Where the chip also shows a number, the light and the number normally answer
        // the same question. Brunch is the deliberate exception: its number counts who
        // serves brunch today -- the list pressing it produces -- while its dot asks
        // whether any of them is serving right now, so the two can differ after the
        // kitchens shut while the day is still a brunch day.
        if (d.n !== null && d.k !== 'brunch')
          expect(d.on, `${t.why}: ${d.k} shows ${d.n} but its dot says ${d.on}`).toBe(d.n > 0);
      }
    });
  }

  test('the dot sits on the time-sensitive chips and nowhere else', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Saturday, so the brunch chip is present
    const row = await page.evaluate(() => [...document.querySelectorAll('#chips .chip')].map(c => ({
      k: c.dataset.k,
      n: c.querySelector('.n') ? c.querySelector('.n').textContent : null,
      dot: !!c.querySelector('.led'),
    })));
    // The five whose count can honestly be zero today carry the light ...
    expect(row.filter(c => c.dot).map(c => c.k).sort())
      .toEqual(['brunch', 'events', 'happy', 'late', 'open']);
    // ... and the four that can never be empty do not, because a light that can never go
    // out is noise and would train the eye off the five that can.
    for (const k of ['eat', 'drink', 'coffee', 'quick']) {
      expect(row.find(c => c.k === k).dot, `${k} carries a dot it can never turn off`).toBe(false);
    }
    // Every chip but Open late shows a number, and it is a real number. Open late is
    // exempt on purpose: its count over-reports what pressing it lists (see index.html).
    for (const c of row) {
      if (c.k === 'late') expect(c.n, 'Open late should carry no count').toBeNull();
      else expect(c.n, `${c.k} shows no count`).toMatch(/^\d+$/);
    }
  });

  test('a pressed chip whose filter matches nothing keeps a grey dot', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Saturday: no happy hour anywhere
    await chip(page, 'happy').click();
    const d = (await dots(page)).find(x => x.k === 'happy');
    expect(d.pressed, 'the click did not press the chip').toBe(true);
    expect(d.on, 'pressing the chip lit its dot -- the dot is following aria-pressed again').toBe(false);
    expect(d.n).toBe(0);
  });

  test('Open now goes grey when nothing is open, though it stays pressed by default', async ({ page }) => {
    await gotoFrozen(page, '2026-12-13T09:00:00Z'); // Sunday 04:00 ET: every venue is closed
    const all = await dots(page);
    const open = all.find(x => x.k === 'open');
    expect(open.pressed, 'Open now is no longer the default filter').toBe(true);
    expect(open.on, 'nothing is open, yet the Open now dot is green').toBe(false);
    // Brunch is the one chip whose number and dot answer different questions: nine
    // places do brunch today, but at 4am none of them is serving it, so the light is out.
    const brunch = all.find(x => x.k === 'brunch');
    expect(brunch.n, 'the count no longer lists who serves brunch today').toBeGreaterThan(0);
    expect(brunch.on, 'brunch is not being served at 4am, yet its dot is green').toBe(false);
  });

  test('the brunch dot tracks who is serving now, not who serves today', async ({ page }) => {
    const at = async iso => {
      await gotoFrozen(page, iso);
      return (await dots(page)).find(x => x.k === 'brunch');
    };
    // Sunday 09:00 ET: every one of them does brunch today, but the kitchens open at 10.
    const before = await at('2026-12-13T14:00:00Z');
    expect(before.on, 'nothing is serving brunch at 9am, yet the dot is green').toBe(false);
    expect(before.n, 'the count is the size of the list, so it stays up').toBeGreaterThan(0);
    // Sunday 11:30 ET: service is on, so the light is.
    const during = await at('2026-12-13T16:30:00Z');
    expect(during.on, 'brunch is being served at 11:30 and the dot is out').toBe(true);
    expect(during.n, 'the count changed with the clock -- it should not').toBe(before.n);
  });

  test('an events-view heading names the date, not only the weekday', async ({ page }) => {
    await gotoFrozen(page, '2026-12-19T18:00:00Z');   // Sat 19 Dec, 13:00 ET -- a match today
    await page.evaluate(() => setView('events'));
    await page.waitForSelector('#events .group h2');
    const heads = await page.locator('#events .group h2').allTextContents();
    expect(heads.length, 'the events view has no headings').toBeGreaterThan(0);
    const DATED = /\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d{1,2} (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b/;
    for (const h of heads)
      expect(h, `the heading "${h}" names no date`).toMatch(DATED);
    // Today and Tomorrow are kept, but only alongside the date.
    expect(heads[0], 'the nearest group is not labelled Today').toContain('Today');
    expect(heads[0]).toMatch(DATED);
  });

  test('a weekly event row shows the date of its next occurrence', async ({ page }) => {
    await gotoFrozen(page, '2026-12-13T14:00:00Z');   // Sun 13 Dec
    const single = await page.evaluate(() => evWhen({days: ['tu'], start: '19:00', end: '22:00'}));
    expect(single, 'a one-day event lost its weekday or its date').toMatch(/^Tue 15 Dec, 7pm\u201310pm$/);
    const range = await page.evaluate(() => evWhen({days: ['sa', 'su'], start: '10:00', end: '14:00'}));
    // The range already names the weekday, so the date must not repeat it: no "Sun 13 Dec"
    // after "Sat–Sun".
    expect(range, 'a multi-day event lost its day range or its date')
      .toMatch(/^Sat\u2013Sun \u00b7 13 Dec, 10am\u20132pm$/);
  });

  // The venue and its note are two different facts, so they get two lines. With the longest
  // name in the data (Kid Shelleen's Charcoal House & Saloon, ~265px of the 308px line) a
  // shared line leaves room for about one word of note -- "Balloon" -- and the rest spills
  // to the next line mid-phrase, which reads as one run-on sentence.
  test('an event row keeps the venue and its note on separate lines', async ({ page }) => {
    await gotoFrozen(page, '2026-12-19T18:00:00Z');   // Sat 19 Dec, 13:00 ET
    await page.evaluate(() => setView('events'));
    await page.waitForSelector('#events .evrow');
    const rows = await page.evaluate(() =>
      [...document.querySelectorAll('#events .evrow')].map(r => {
        const w = r.querySelector('.evwhere'), n = r.querySelector('.evnote');
        const wb = w.getBoundingClientRect(), nb = n ? n.getBoundingClientRect() : null;
        return { where: w.textContent.trim(), note: n ? n.textContent.trim() : null,
                 // the note's own line starts at or below the venue's baseline line
                 separate: nb ? nb.top >= wb.bottom - 1 : true };
      }));
    expect(rows.length, 'the events view rendered no rows').toBeGreaterThan(0);
    const noted = rows.filter(r => r.note);
    expect(noted.length, 'no row carried a note, so this test proves nothing').toBeGreaterThan(0);
    for (const r of rows) {
      // '·' is the old join between the venue and its note. It must not be back.
      expect(r.where, `the venue still carries its note: "${r.where}"`).not.toContain('\u00b7');
      expect(r.separate, `the note "${r.note}" shares the venue's line`).toBe(true);
    }
    // The case that motivated the split: a long name that would otherwise crowd its note.
    expect(rows.some(r => r.note && r.where.length >= 25),
      'no long venue name with a note is present, so the crowding case is untested').toBe(true);
  });

  // The light has to be legible on the chip it sits on, and that background changes with
  // the pressed state -- so the green is picked per background. A single #7BD9A5 measures
  // 1.7:1 on the white chip: present in the DOM, invisible on screen.
  test('the lit dot clears 3:1 against the chip it sits on, in both states', async ({ page }) => {
    await gotoFrozen(page, '2026-12-12T17:00:00Z'); // Sat noon: Open now and Brunch are lit
    const check = async label => {
      const lit = (await dots(page)).filter(x => x.on);
      expect(lit.length, `${label}: no chip is lit`).toBeGreaterThan(0);
      for (const d of lit) {
        const r = ratio(rgb(d.bg), rgb(d.chipBg));
        expect(r, `${label}: the ${d.k} dot ${d.bg} on ${d.chipBg} is ${r.toFixed(2)}:1`)
          .toBeGreaterThanOrEqual(3);
      }
      return lit.map(d => d.k);
    };
    // The chip transitions its background over .15s, so a reading taken mid-transition is
    // the OLD fill paired with the NEW dot -- a ratio that measures nothing. Settle first.
    const settled = want => expect.poll(async () =>
      (await dots(page)).find(x => x.k === 'open').chipBg).toBe(want);
    // Open now is pressed by default, so its lit dot sits on the brand fill.
    await settled('rgb(27, 58, 91)');
    expect(await check('pressed')).toContain('open');
    // Unpress it: the same chip is white now, and Brunch was never pressed.
    await chip(page, 'open').click();
    await settled('rgb(255, 255, 255)');
    const keys = await check('unpressed');
    expect(keys).toContain('open');
    expect(keys).toContain('brunch');
  });

  // A dropped share-card tag is invisible: the page still works, the link still opens, it
  // just renders as a bare URL instead of a card, and nobody notices for months. So the
  // tags are pinned, along with the one failure mode a browser cannot show you -- an
  // og:image naming a file that is not in the repo, which 404s only for the scraper.
  // og:url and rel=canonical stay absent ON PURPOSE until the DNS switch: both have to
  // name a host, and tsqwilmington.com still serves Hostinger's parked noindex page.
  test('the head carries a share card whose image actually exists', async ({ page }) => {
    const fs = require('node:fs');
    const path = require('node:path');
    await page.goto('/index.html', { waitUntil: 'domcontentloaded' });
    const head = await page.evaluate(() => {
      const meta = sel => document.head.querySelector(sel)?.getAttribute('content') ?? null;
      return {
        title: document.title,
        ogTitle: meta('meta[property="og:title"]'),
        ogDesc: meta('meta[property="og:description"]'),
        ogImage: meta('meta[property="og:image"]'),
        ogType: meta('meta[property="og:type"]'),
        twCard: meta('meta[name="twitter:card"]'),
        ogUrl: meta('meta[property="og:url"]'),
        robots: meta('meta[name="robots"]'),
        canonical: document.head.querySelector('link[rel="canonical"]')?.getAttribute('href') ?? null,
      };
    });
    // The title has to name the place and the category; the old "TSQ - Eat & Drink" named neither.
    expect(head.title, 'the title lost the place name').toContain('Trolley Square');
    expect(head.title, 'the title lost the place name').toContain('Wilmington');
    expect(head.ogTitle, 'the card title disagrees with the page title').toBe(head.title);
    expect(head.ogType).toBe('website');
    expect(head.twCard).toBe('summary_large_image');
    expect((head.ogDesc || '').length, 'the card has no usable description').toBeGreaterThan(50);
    // A scraper cannot resolve a relative image, so this must be absolute...
    expect(head.ogImage, 'og:image is missing or not absolute').toMatch(/^https:\/\//);
    // ...and it must name a file that is actually in the repo. This is the silent one.
    const named = path.basename(new URL(head.ogImage).pathname);
    expect(fs.existsSync(path.join(__dirname, '..', named)),
      `og:image names ${named}, which is not in the repo`).toBe(true);
    expect(head.ogUrl, 'og:url must stay absent until the DNS switch').toBeNull();
    expect(head.canonical, 'canonical must stay absent until the DNS switch').toBeNull();
    expect(head.robots, 'a robots meta tag would make the page unindexable').toBeNull();
  });

  // The ball is the only thing in the events list that says "this is a match", so it has
  // to mean something: on every fixture, and on nothing else. Two silent failure modes are
  // pinned here -- the mark leaking onto ordinary events (where it would be noise), and the
  // mark being announced by a screen reader even though the words beside it already name
  // the match ("Liverpool v Tottenham Hotspur").
  test('only a fixture carries the soccer ball, and it is hidden from screen readers', async ({ page }) => {
    // Sat 19 Dec 2026, 13:00 Wilmington -- a day a Liverpool fixture falls on.
    await page.clock.setFixedTime(new Date('2026-12-19T18:00:00Z'));

    // The events list is the view where a match sits among music bingo and trivia nights,
    // which is where the mark earns its place.
    await page.goto('/index.html#events');
    await page.waitForFunction(() => document.querySelectorAll('#events .evrow').length > 0);
    const rows = await page.$$eval('#events .evrow', els => els.map(e => {
      const mark = e.querySelector('.evtitle .emjfx');
      return {
        text: (e.querySelector('.evtitle') || {}).textContent || '',
        ball: Boolean(mark),
        hidden: mark ? mark.getAttribute('aria-hidden') : null,
      };
    }));
    const marked = rows.filter(r => r.ball);
    const plain = rows.filter(r => !r.ball);
    expect(marked.length, 'no fixture row carried the ball').toBeGreaterThan(0);
    expect(plain.length, 'every row carried a ball, so the mark distinguishes nothing').toBeGreaterThan(0);
    for (const r of marked) {
      expect(r.text, `"${r.text}" carries the ball but is not a fixture`).toMatch(/\sv\s/);
      expect(r.hidden, 'the ball is decorative and must be hidden from screen readers').toBe('true');
    }
    for (const r of plain) {
      expect(r.text, `"${r.text}" is not a fixture and must not carry the ball`).not.toContain('\u26bd');
    }

    // The card tag carries the same mark. It is also the tag that can run longest
    // ("Wolverhampton Wanderers v Liverpool - Today"), so it has to be allowed to wrap:
    // measured at 281px against the 254px a 320px card gives, nowrap overflows instead.
    await page.goto('/index.html');
    await page.waitForFunction(() => document.querySelectorAll('.card').length > 0);
    const tag = page.locator('.tag.fx').first();
    await expect(tag).toBeVisible();
    expect(await tag.locator('.emjfx').count(), 'the fixture tag lost its ball').toBe(1);
    expect(await tag.evaluate(el => getComputedStyle(el).whiteSpace),
      'a nowrap fixture tag overflows a narrow card instead of wrapping').toBe('normal');
  });
});


