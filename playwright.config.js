// Playwright config for the Trolley Square guide.
//
// This is the repo's ONLY dev dependency. The site itself still ships as a single
// hand-written index.html with no build step and no runtime dependencies -- nothing
// here changes what gets published to Pages.
//
// The suite exists because the filter row is driven by the clock, which is where both
// of this site's real bugs have come from.
const { defineConfig, devices } = require('@playwright/test');

const PORT = Number(process.env.PORT || 8911);

module.exports = defineConfig({
  testDir: './tests',
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',

  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: 'on-first-retry',
    screenshot: 'only-on-failure',
  },

  // The site is mobile-first, and the filter row is the thing under test -- so test it
  // at a phone viewport, which is also the width where the row wraps.
  projects: [{ name: 'mobile-chromium', use: { ...devices['Pixel 7'] } }],

  // Plain python3 static server: no dependency, and it is what ubuntu-latest has.
  // Reuses a dev server already running locally (e.g. tools/webdev/nocache-server.py).
  webServer: {
    command: `python3 -m http.server ${PORT} --bind 127.0.0.1`,
    url: `http://127.0.0.1:${PORT}/index.html`,
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
});
