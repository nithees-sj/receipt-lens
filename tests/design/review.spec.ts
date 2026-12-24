import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';
import { SCREEN_STATES, type ScreenState } from './states';

/**
 * The design review: every screen and state at a phone and a desktop width,
 * with a full-page screenshot, an axe accessibility scan, and a check that
 * nothing makes the page scroll sideways (also at 768 and 1536 wide).
 */

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '../..');
const ROUND = process.env.REVIEW_ROUND ?? '1';
const OUT = join(ROOT, 'docs/screenshots/review', `round-${ROUND}`);
const WIDTHS = [
  { label: 'phone', width: 360, height: 800, shot: true },
  { label: 'tablet', width: 768, height: 1024, shot: false },
  { label: 'desktop', width: 1280, height: 800, shot: true },
  { label: 'wide', width: 1536, height: 900, shot: false },
] as const;
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

async function open(page: Page, state: ScreenState): Promise<void> {
  const params = new URLSearchParams();
  params.set('scenario', state.scenario ?? 'guest');
  if (state.session) params.set('session', state.session);
  const [path, query = ''] = state.path.split('?');
  for (const [key, value] of new URLSearchParams(query)) params.set(key, value);
  await page.goto(`${path ?? '/'}?${params.toString()}`);
  await page.evaluate(() => document.fonts.ready);
  if (state.scenario !== 'loading') await page.waitForLoadState('networkidle');
  if (state.offline) {
    await page.context().setOffline(true);
    await page.evaluate(() => window.dispatchEvent(new Event('offline')));
  }
  if (state.act) await state.act(page);
  // Let any final paint and image decoding finish.
  await page.waitForTimeout(300);
}

for (const state of SCREEN_STATES) {
  for (const size of WIDTHS) {
    const isPhone = size.width < 900;
    if (state.only === 'phone' && !isPhone) continue;
    if (state.only === 'desktop' && isPhone) continue;

    test(`${state.name} at ${String(size.width)}`, async ({ page }) => {
      await page.setViewportSize({ width: size.width, height: size.height });
      await open(page, state);

      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect.soft(overflow, 'the page must not scroll sideways').toBeLessThanOrEqual(0);

      if (size.shot) {
        mkdirSync(OUT, { recursive: true });
        await page.screenshot({
          path: join(OUT, `${state.name}-${String(size.width)}.png`),
          fullPage: true,
        });
        const scan = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
        const problems = scan.violations.map((v) => ({
          id: v.id,
          impact: v.impact,
          help: v.help,
          targets: v.nodes.map((n) => n.target.join(' ')).slice(0, 5),
        }));
        if (problems.length > 0) {
          writeFileSync(
            join(OUT, `${state.name}-${String(size.width)}.axe.json`),
            `${JSON.stringify(problems, null, 2)}\n`,
          );
        }
        expect.soft(problems, 'axe found accessibility problems').toEqual([]);
      }
    });
  }
}
