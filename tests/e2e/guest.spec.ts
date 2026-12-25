import {
  PHOTO,
  addPhotos,
  billRow,
  billRows,
  expect,
  openBill,
  startGuest,
  test,
  todayInWords,
} from './support';

test('a guest reads a photo of a bill and sees what was read', async ({ page }) => {
  await startGuest(page);
  await expect(page.getByText('3 reads left')).toBeVisible();

  await addPhotos(page, PHOTO.gulmohar);
  const row = billRow(page, 'Gulmohar Sweets');
  // The fake reader takes 3 seconds, like a real model, so the yellow states show first.
  await expect(page.getByText(/Waiting|Reading/).first()).toBeVisible();
  await expect(row).toContainText('Done');
  await expect(row).toContainText('₹1,058.00');
  await expect(page.getByText('2 reads left')).toBeVisible();
  await expect(billRows(page)).toHaveCount(9);

  await openBill(page, 'Gulmohar Sweets');
  await expect(page.getByText('Adds up')).toBeVisible();
  // The photo comes straight from storage with a link signed for 5 minutes.
  const photo = page.getByRole('img', { name: 'The bill from Gulmohar Sweets, as photographed' });
  await expect(photo).toBeVisible();
  await expect
    .poll(() => photo.evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
});

test('the same photo twice is refused before a read is used', async ({ page }) => {
  await startGuest(page);
  await addPhotos(page, PHOTO.shreeGanesh);
  // The sample bills were added when the guest session started, today.
  await expect(page.getByRole('alert')).toHaveText(
    `You already added this bill on ${todayInWords()}.`,
  );
  await expect(page.getByText('3 reads left')).toBeVisible();
  await page.getByRole('link', { name: 'Open that bill' }).click();
  await expect(
    page.getByRole('heading', { name: 'Shree Ganesh Kirana Stores', level: 1 }),
  ).toBeVisible();
});

test('a photo that is not a bill says so and can only be deleted', async ({ page }) => {
  await startGuest(page);
  await addPhotos(page, PHOTO.notABill);
  const row = page.getByRole('link', { name: /Not a bill/ });
  await expect(row).toBeVisible();
  await row.click();
  await expect(page.getByRole('button', { name: 'Correct details' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Delete' }).click();
  await page.getByRole('button', { name: 'Delete the bill' }).click();
  await expect(page.getByRole('link', { name: /Not a bill/ })).toHaveCount(0);
  await expect(billRows(page)).toHaveCount(8);
});

test('a guest who has used three reads is told when more are allowed', async ({ page }) => {
  await startGuest(page);
  await addPhotos(page, PHOTO.nandini, PHOTO.gulmohar, PHOTO.thakur, PHOTO.neelgiri);
  await expect(page.getByText('0 reads left')).toBeVisible();
  await expect(page.getByRole('alert')).toHaveText(
    'You have used the 3 free reads in this guest session. Create an account to read 25 bills a day.',
  );
  await expect(billRows(page)).toHaveCount(11);
});

test('the camera is offered on touch screens only', async ({ page, isMobile }) => {
  await startGuest(page);
  await page.getByRole('button', { name: 'Add bills' }).click();
  await expect(page.getByRole('menuitem', { name: 'Choose photos' })).toBeVisible();
  await expect(page.getByRole('menuitem', { name: 'Take a photo' })).toHaveCount(isMobile ? 1 : 0);
});
