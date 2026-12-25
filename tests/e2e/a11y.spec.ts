import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, openBill, startGuest, test } from './support';

// The same rules as the design review, here on real data from the local backend.
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'];

// Animations finish at once, so colours are measured at rest.
test.use({ reducedMotion: 'reduce' });

async function expectNoProblems(page: Page, screen: string): Promise<void> {
  const scan = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  const problems = scan.violations.map((v) => `${v.id}: ${v.help} (${String(v.nodes.length)})`);
  expect(problems, `accessibility problems on ${screen}`).toEqual([]);
}

test('screens for people who are not signed in have no accessibility problems', async ({
  page,
}) => {
  for (const [path, heading] of [
    ['/', 'Photograph a bill. See where the money went.'],
    ['/sign-in', 'Sign in'],
    ['/sign-up', 'Create an account'],
    ['/forgot-password', 'Forgot your password?'],
    ['/privacy', 'Privacy'],
    ['/behind-the-scenes', 'Behind the scenes'],
    ['/no-such-page', null],
  ] as const) {
    await page.goto(path);
    if (heading) await expect(page.getByRole('heading', { name: heading, level: 1 })).toBeVisible();
    else await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expectNoProblems(page, path);
  }
});

test('signed-in screens with real data have no accessibility problems', async ({ page }) => {
  await startGuest(page);
  await expectNoProblems(page, 'bills');

  await page.getByRole('button', { name: 'Filters' }).click();
  await expectNoProblems(page, 'bills with filters open');

  await openBill(page, 'Lakeview Stationers');
  await expectNoProblems(page, 'a bill that needs a check');
  await page.getByRole('button', { name: 'Correct details' }).click();
  await expect(page.getByRole('form', { name: 'Correct the bill details' })).toBeVisible();
  await expectNoProblems(page, 'the correction form');
  await page.getByRole('button', { name: 'Cancel' }).click();

  await page.goto('/bills');
  await openBill(page, 'Terminal Two Duty Free');
  await expectNoProblems(page, 'a bill in another currency');

  await page.getByRole('link', { name: 'Spending' }).first().click();
  await expect(page.getByRole('heading', { name: 'Spending', level: 1 })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Total' })).toBeVisible();
  await expectNoProblems(page, 'spending');

  await page.getByRole('link', { name: 'Account' }).first().click();
  await expect(page.getByRole('heading', { name: 'Account', level: 1 })).toBeVisible();
  await expectNoProblems(page, 'account');
  await page.getByRole('button', { name: 'Delete my account' }).click();
  await expect(page.getByRole('alertdialog')).toBeVisible();
  await expectNoProblems(page, 'the delete dialog');
});
