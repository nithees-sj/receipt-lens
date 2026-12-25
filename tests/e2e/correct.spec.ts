import { readFile } from 'node:fs/promises';
import type { Page } from '@playwright/test';
import { backToBills, billRow, expect, openBill, startGuest, test } from './support';

// Lakeview Stationers is the sample that needs a check: its printed lines add up to ₹920.00 but
// its printed total is ₹932.00, the shop's own mistake. One test corrects a line so they agree;
// another accepts the bill as printed.

async function openSpending(page: Page): Promise<void> {
  await page.getByRole('link', { name: 'Spending' }).first().click();
  await expect(page.getByRole('heading', { name: 'Spending', level: 1 })).toBeVisible();
}

test('correcting a bill runs the check again and the bill then counts in spending', async ({
  page,
}) => {
  await startGuest(page);
  await openSpending(page);
  const total = page.getByRole('region', { name: 'Total' });
  await expect(total).toContainText('₹1,174.00');
  await expect(total).toContainText('across 4 bills');
  await expect(page.getByText('1 bill needs your check and is not counted yet.')).toBeVisible();

  await page.getByRole('link', { name: 'Bills' }).first().click();
  await openBill(page, 'Lakeview Stationers');
  await expect(page.getByText('Off by ₹12.00')).toBeVisible();
  await page.getByRole('button', { name: 'Correct details' }).click();
  const glue = page.getByRole('textbox', { name: 'Amount' }).nth(4);
  await expect(glue).toHaveValue('75.00');
  await glue.fill('87.00');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText('Changes saved. The bill adds up.')).toBeVisible();
  await expect(page.getByText('Adds up', { exact: true })).toBeVisible();

  await openSpending(page);
  await expect(total).toContainText('₹2,106.00');
  await expect(total).toContainText('across 5 bills');
  await expect(page.getByText(/not counted yet/)).toHaveCount(0);
});

test('spending downloads as a CSV that is safe to open in a spreadsheet', async ({ page }) => {
  await startGuest(page);
  await openSpending(page);
  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download CSV' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^receipt-lens-\d{4}-\d{2}\.csv$/);
  const path = await file.path();
  const lines = (await readFile(path, 'utf8')).trim().split(/\r?\n/);
  expect(lines[0]).toBe('Date,Shop,Category,Currency,Total');
  // Done bills only, newest first; a refund stays a number; other currencies keep their own.
  expect(lines).toContain('2026-12-21,Shree Ganesh Kirana Stores,Groceries,INR,1915.00');
  expect(lines).toContain('2026-12-09,Hill Road Home Centre,Home,INR,-1698.00');
  expect(lines).toContain('2026-12-05,Terminal Two Duty Free,Shopping,USD,114.50');
  expect(lines.some((line) => line.includes('Lakeview'))).toBe(false);
});

test('a bill that really does not add up can be accepted as it is', async ({ page }) => {
  await startGuest(page);
  await openBill(page, 'Lakeview Stationers');
  await page.getByRole('button', { name: 'Accept as it is' }).click();
  await expect(page.getByText('Bill accepted as it is.')).toBeVisible();
  await expect(page.getByText('Off by ₹12.00')).toBeVisible();
  await expect(page.getByText('· accepted')).toBeVisible();
  await backToBills(page);
  await expect(billRow(page, 'Lakeview Stationers')).toContainText('Done');
});

test('two tabs editing the same bill do not overwrite each other silently', async ({
  page,
  context,
}) => {
  await startGuest(page);
  await openBill(page, 'Kaveri Medicals');
  const url = page.url();
  const other = await context.newPage();
  await other.goto(url);
  await expect(other.getByRole('heading', { name: 'Kaveri Medicals', level: 1 })).toBeVisible();

  // Both tabs start editing the same version.
  await page.getByRole('button', { name: 'Correct details' }).click();
  await other.getByRole('button', { name: 'Correct details' }).click();

  await page.getByRole('textbox', { name: 'Shop' }).fill('Kaveri Medicals and General Stores');
  await page.getByRole('button', { name: 'Save changes' }).click();
  await expect(page.getByText(/^Changes saved/)).toBeVisible();

  await other.getByRole('textbox', { name: 'Shop' }).fill('Kaveri Chemists');
  await other.getByRole('button', { name: 'Save changes' }).click();
  const conflict = other.getByRole('dialog', { name: 'This bill changed somewhere else' });
  await expect(conflict).toBeVisible();
  await conflict.getByRole('button', { name: 'Show the newer version' }).click();
  await expect(
    other.getByRole('heading', { name: 'Kaveri Medicals and General Stores', level: 1 }),
  ).toBeVisible();
});
