import type { Locator, Page } from '@playwright/test';
import { billRow, expect, startGuest, test } from './support';

test.skip(({ isMobile }) => isMobile, 'keyboard use is tested at desktop size');

/** Press Tab until the element has focus, and check that the focus can be seen. */
async function tabTo(page: Page, target: Locator, most = 60): Promise<void> {
  for (let i = 0; i < most; i += 1) {
    await page.keyboard.press('Tab');
    if (await target.evaluate((el) => el === document.activeElement)) {
      expect(await target.evaluate((el) => el.matches(':focus-visible'))).toBe(true);
      const ring = await target.evaluate((el) => {
        const style = getComputedStyle(el);
        return style.outlineStyle !== 'none' || style.boxShadow !== 'none';
      });
      expect(ring, 'a visible focus ring').toBe(true);
      return;
    }
  }
  throw new Error(`Tab never reached ${String(target)}`);
}

test('the main task can be done with the keyboard alone', async ({ page }) => {
  await page.goto('/');
  await tabTo(page, page.getByRole('button', { name: 'Try it now' }));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();

  // Add a sample photo: menu, then the sample dialog.
  await tabTo(page, page.getByRole('button', { name: 'Add bills' }));
  await page.keyboard.press('Enter');
  // The camera choice shows on phones only, so the sample is the second or third item.
  await expect(page.getByRole('menuitem').first()).toBeFocused();
  const sample = page.getByRole('menuitem', { name: 'Use a sample photo' });
  for (
    let i = 0;
    i < 3 && !(await sample.evaluate((el) => el === document.activeElement));
    i += 1
  ) {
    await page.keyboard.press('ArrowDown');
  }
  await expect(sample).toBeFocused();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Use a sample photo' });
  await expect(dialog).toBeVisible();
  await tabTo(page, dialog.getByRole('button', { name: 'Gulmohar Sweets' }));
  await page.keyboard.press('Enter');
  await expect(billRow(page, 'Gulmohar Sweets')).toContainText('Done');

  // Open it, move to the next bill with the arrow key and back.
  await tabTo(page, billRow(page, 'Gulmohar Sweets'));
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Gulmohar Sweets', level: 1 })).toBeVisible();
  await page.keyboard.press('ArrowRight');
  await expect(page.getByRole('heading', { level: 1 }).last()).not.toHaveText('Gulmohar Sweets');
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByRole('heading', { name: 'Gulmohar Sweets', level: 1 })).toBeVisible();

  // Correct the shop name and save with Enter.
  await tabTo(page, page.getByRole('button', { name: 'Correct details' }));
  await page.keyboard.press('Enter');
  const shop = page.getByRole('textbox', { name: 'Shop' });
  await tabTo(page, shop);
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type('Gulmohar Sweets and Namkeen');
  await page.keyboard.press('Enter');
  await expect(page.getByText(/^Changes saved/)).toBeVisible();
  await expect(
    page.getByRole('heading', { name: 'Gulmohar Sweets and Namkeen', level: 1 }),
  ).toBeVisible();
});
