import { resolve } from 'node:path';
import {
  test as base,
  expect,
  type BrowserContext,
  type Locator,
  type Page,
} from '@playwright/test';

export { expect };

const SAMPLES = resolve(import.meta.dirname, '../../web/public/samples');

/** Photos the fake reader knows (see api/src/receipt_lens/reader/fake.py). */
export const PHOTO = {
  nandini: resolve(SAMPLES, 'try/01-nandini-fruits.jpg'),
  gulmohar: resolve(SAMPLES, 'try/02-gulmohar-sweets.jpg'),
  thakur: resolve(SAMPLES, 'try/03-thakur-dhaba.jpg'),
  neelgiri: resolve(SAMPLES, 'try/04-neelgiri-hardware.jpg'),
  notABill: resolve(SAMPLES, 'edge/01-not-a-bill.jpg'),
  /** Already in every guest's sample bills. */
  shreeGanesh: resolve(SAMPLES, 'guest/01-shree-ganesh-kirana.jpg'),
} as const;

/**
 * Collects what the browser reports that no test expects: script errors and anything the
 * Content-Security-Policy blocks. Chrome also logs each refused request ("Failed to load
 * resource"); some tests cause those on purpose and check what the person sees instead.
 */
function watch(context: BrowserContext, problems: string[]): void {
  const attach = (page: Page): void => {
    page.on('pageerror', (error) => problems.push(`script error: ${error.message}`));
    page.on('console', (message) => {
      if (message.type() !== 'error') return;
      const text = message.text();
      if (text.startsWith('Failed to load resource')) return;
      problems.push(text);
    });
  };
  context.pages().forEach(attach);
  context.on('page', attach);
}

export const test = base.extend<{ problems: string[] }>({
  problems: [
    async ({ context }, use) => {
      const problems: string[] = [];
      watch(context, problems);
      await use(problems);
      expect(problems, 'problems the browser reported').toEqual([]);
    },
    { auto: true },
  ],
});

/** The rows of the bills list (not the previous and next links of an open bill). */
export const billRows = (page: Page): Locator => page.locator('main li a[href^="/bills/"]');

/** Today in India as the app writes it in sentences, such as "25 December". */
export const todayInWords = (): string =>
  new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'long',
    timeZone: 'Asia/Kolkata',
  }).format(new Date());

export const billRow = (page: Page, shop: string): Locator =>
  page.getByRole('link', { name: new RegExp(shop) });

export async function startGuest(page: Page): Promise<void> {
  await page.goto('/');
  await page.getByRole('button', { name: 'Try it now' }).click();
  await expect(page).toHaveURL(/\/bills$/);
  await expect(billRows(page)).toHaveCount(8);
}

/** Add photos the way a person does: Add bills, Choose photos, pick files. */
export async function addPhotos(page: Page, ...paths: string[]): Promise<void> {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Add bills' }).click();
  await page.getByRole('menuitem', { name: 'Choose photos' }).click();
  await (await chooser).setFiles(paths);
}

/** No sideways scrolling: on a phone, a page wider than the screen makes the browser zoom out. */
export async function expectNoSidewaysScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'pixels the page is wider than the screen').toBeLessThanOrEqual(0);
}

export async function openBill(page: Page, shop: string): Promise<void> {
  await billRow(page, shop).click();
  await expect(page.getByRole('heading', { name: shop, level: 1 })).toBeVisible();
  await expectNoSidewaysScroll(page);
}

/** Back to the list: on a phone the bill fills the screen; on a desktop the list stays beside it. */
export async function backToBills(page: Page): Promise<void> {
  const allBills = page.getByRole('link', { name: 'All bills' });
  if (await allBills.isVisible()) await allBills.click();
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();
}
