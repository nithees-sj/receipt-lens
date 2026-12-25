import {
  PHOTO,
  addPhotos,
  backToBills,
  billRow,
  billRows,
  expect,
  openBill,
  startGuest,
  test,
} from './support';

const STORAGE = /127\.0\.0\.1:5301\/receipt-lens-photos-local/;

test('an upload on a slow connection shows its progress and finishes', async ({ page }) => {
  await startGuest(page);
  // Roughly a weak mobile connection: 400 ms round trips and 50 kB/s each way.
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Network.emulateNetworkConditions', {
    offline: false,
    latency: 400,
    downloadThroughput: 50 * 1024,
    uploadThroughput: 50 * 1024,
  });
  await addPhotos(page, PHOTO.thakur);
  await expect(page.getByText(/Uploading/).first()).toBeVisible();
  await expect(billRow(page, 'Thakur Dhaba')).toContainText('Done', { timeout: 45_000 });
});

test('an upload that loses the connection carries on when the connection is back', async ({
  page,
  context,
}) => {
  await startGuest(page);
  let dropped = false;
  await page.route(STORAGE, async (route) => {
    if (dropped || route.request().method() !== 'POST') return route.continue();
    dropped = true;
    await context.setOffline(true);
    return route.abort('internetdisconnected');
  });
  await addPhotos(page, PHOTO.neelgiri);
  await expect(
    page.getByText('The upload stopped. It will carry on when you are back online.'),
  ).toBeVisible();
  await context.setOffline(false);
  await expect(billRow(page, 'Neelgiri Hardware')).toContainText('Done', { timeout: 30_000 });
  await expect(page.getByText('2 reads left')).toBeVisible();
});

test('closing the tab before the upload is reported does not stop the read', async ({
  page,
  context,
}) => {
  await startGuest(page);
  // The photo reaches storage, then the tab closes before telling the API. The storage event
  // alone must get the bill read.
  const reported = new Promise<void>((resolve) => {
    void page.route('**/api/bills/*/uploaded', async (route) => {
      await route.abort();
      resolve();
    });
  });
  await addPhotos(page, PHOTO.nandini);
  await reported;
  await page.close();

  const again = await context.newPage();
  await again.goto('/bills');
  await expect(billRows(again)).toHaveCount(9);
  await expect(billRow(again, 'Nandini Fruits and Vegetables')).toContainText('Done', {
    timeout: 30_000,
  });
});

test('the back button returns to the list with its filters', async ({ page }) => {
  await startGuest(page);
  await page.getByRole('button', { name: 'Filters' }).click();
  await page.getByRole('button', { name: / State$/ }).click();
  await page.getByRole('option', { name: 'Needs your check' }).click();
  await expect(page).toHaveURL(/state=needs_check/);
  await expect(billRows(page)).toHaveCount(1);

  await openBill(page, 'Lakeview Stationers');
  await page.goBack();
  await expect(page).toHaveURL(/\/bills\?.*state=needs_check/);
  await expect(billRows(page)).toHaveCount(1);
  await expect(billRow(page, 'Lakeview Stationers')).toBeVisible();

  await page.goForward();
  await expect(page.getByRole('heading', { name: 'Lakeview Stationers', level: 1 })).toBeVisible();
  await backToBills(page);
});
