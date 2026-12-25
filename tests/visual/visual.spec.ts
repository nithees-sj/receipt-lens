import { expect, test } from '@playwright/test';
import { open, SCREEN_STATES } from '../design/states';

/**
 * Screenshots compared pixel by pixel with the committed baselines in visual/baselines. They
 * are made and compared inside the Playwright container (visual/run.sh), so fonts and
 * rendering are the same on every machine and in CI. The clock is fixed and animations are
 * stopped, so the pages are the same on every run.
 */

const SHOWN = [
  'start',
  'sign-in',
  'bills-guest',
  'bills-every-state',
  'bill-done',
  'bill-mismatch',
  'bill-editing',
  'spending',
  'behind-the-scenes-measured',
  'account-guest',
  'not-found',
];
const SIZES = [
  { label: 'phone', width: 360, height: 800 },
  { label: 'desktop', width: 1280, height: 800 },
] as const;

test.use({ reducedMotion: 'reduce', locale: 'en-IN', timezoneId: 'Asia/Kolkata' });

for (const name of SHOWN) {
  const state = SCREEN_STATES.find((s) => s.name === name);
  if (!state) throw new Error(`No design state called ${name}`);
  for (const size of SIZES) {
    if (state.only === 'phone' && size.label !== 'phone') continue;
    if (state.only === 'desktop' && size.label !== 'desktop') continue;
    test(`${name} at ${size.label} size looks the same as its baseline`, async ({ page }) => {
      await page.clock.setFixedTime(new Date('2026-12-25T10:00:00+05:30'));
      await page.setViewportSize({ width: size.width, height: size.height });
      await open(page, state);
      await expect(page).toHaveScreenshot(`${name}-${size.label}.png`, { fullPage: true });
    });
  }
}
