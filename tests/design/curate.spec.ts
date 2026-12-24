import { mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from '@playwright/test';

/**
 * The few screenshots the README shows, taken from the mock build with sample
 * data. They are a design preview: stage 8 replaces them with the live site.
 * Run with CURATE=1.
 */

const OUT = join(dirname(fileURLToPath(import.meta.url)), '../../docs/screenshots/design-preview');

const SHOTS = [
  { name: 'phone-start', path: '/?scenario=guest', phone: true },
  { name: 'phone-bills', path: '/bills?scenario=states&session=member', phone: true },
  {
    name: 'phone-bill-adds-up',
    path: '/bills/b0001?scenario=guest&session=guest',
    phone: true,
    scrollTo: 'Total',
  },
  {
    name: 'phone-bill-off-by',
    path: '/bills/b0004?scenario=guest&session=guest',
    phone: true,
    scrollTo: 'Difference',
  },
  { name: 'phone-spending', path: '/spending?scenario=guest&session=guest', phone: true },
  { name: 'desktop-bill', path: '/bills/b0004?scenario=guest&session=guest', phone: false },
  { name: 'desktop-spending', path: '/spending?scenario=guest&session=guest', phone: false },
];

test.describe('curated screenshots', () => {
  test.skip(!process.env.CURATE, 'Set CURATE=1 to refresh the README screenshots');

  for (const shot of SHOTS) {
    test(shot.name, async ({ browser }) => {
      const context = await browser.newContext({
        viewport: shot.phone ? { width: 360, height: 780 } : { width: 1280, height: 800 },
        deviceScaleFactor: 2,
        hasTouch: shot.phone,
        isMobile: shot.phone,
        locale: 'en-IN',
        timezoneId: 'Asia/Kolkata',
        reducedMotion: 'reduce',
      });
      const page = await context.newPage();
      await page.goto(shot.path);
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState('networkidle');
      if (shot.scrollTo) {
        await page.getByText(shot.scrollTo, { exact: true }).first().scrollIntoViewIfNeeded();
        await page.mouse.wheel(0, 120);
      }
      await page.waitForTimeout(400);
      mkdirSync(OUT, { recursive: true });
      await page.screenshot({ path: join(OUT, `${shot.name}.png`) });
      await context.close();
    });
  }
});
