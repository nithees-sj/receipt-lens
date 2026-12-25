import { expect, startGuest, test } from './support';

const PASSWORD = 'paper-lantern-41';

test('a person creates an account, confirms it, signs out and signs back in', async ({ page }) => {
  const email = `member-${crypto.randomUUID().slice(0, 8)}@example.com`;
  await page.goto('/');
  await page.getByRole('main').getByRole('link', { name: 'Sign in' }).click();
  await page.getByRole('link', { name: 'Create an account' }).click();
  // Both screens have Email and Password: type only once the new one is showing.
  await expect(page.getByRole('heading', { name: 'Create an account', level: 1 })).toBeVisible();
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();

  // The local stand-in for Cognito accepts any code; real codes are tested live.
  await expect(page.getByRole('heading', { name: 'Confirm your email' })).toBeVisible();
  await page.getByLabel('Code').fill('123456');
  await page.getByRole('button', { name: 'Confirm email' }).click();
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();
  await expect(page.getByText('No bills yet')).toBeVisible();
  await expect(page.getByText('25 reads left today')).toBeVisible();

  await page.getByRole('link', { name: 'Account' }).first().click();
  await expect(page.getByText(email)).toBeVisible();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Try it now' })).toBeVisible();

  await page.getByRole('main').getByRole('link', { name: 'Sign in' }).click();
  await expect(page.getByRole('heading', { name: 'Sign in', level: 1 })).toBeVisible();
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill('not-the-password');
  await page.getByRole('button', { name: 'Sign in' }).last().click();
  await expect(page.getByRole('alert')).toHaveText(
    'That email and password do not match. Check them and try again.',
  );
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Sign in' }).last().click();
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();

  // A reload keeps the session: the access token is refreshed from the kept refresh token.
  await page.reload();
  await expect(page.getByText('25 reads left today')).toBeVisible();
});

test('a person who forgot their password sets a new one', async ({ page }) => {
  const email = `member-${crypto.randomUUID().slice(0, 8)}@example.com`;
  await page.goto('/sign-up');
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill(PASSWORD);
  await page.getByRole('button', { name: 'Create account' }).click();
  await page.getByLabel('Code').fill('123456');
  await page.getByRole('button', { name: 'Confirm email' }).click();
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();
  await page.getByRole('link', { name: 'Account' }).first().click();
  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Try it now' })).toBeVisible();

  await page.goto('/sign-in');
  await page.getByRole('link', { name: 'Forgot your password?' }).click();
  await expect(
    page.getByRole('heading', { name: 'Forgot your password?', level: 1 }),
  ).toBeVisible();
  await page.getByLabel('Email').fill(email);
  await page.getByRole('button', { name: 'Send reset code' }).click();
  await page.getByLabel('Code').fill('654321');
  await page.getByLabel('New password').fill('river-stone-58x');
  await page.getByRole('button', { name: 'Set new password' }).click();
  await expect(page.getByText('Your password is changed. Sign in with the new one.')).toBeVisible();
  await page.getByLabel('Password').fill('river-stone-58x');
  await page.getByRole('button', { name: 'Sign in' }).last().click();
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toBeVisible();
});

test('deleting the account removes everything and ends the session', async ({ page }) => {
  await startGuest(page);
  await page.getByRole('link', { name: 'Account' }).first().click();
  await page.getByRole('button', { name: 'Delete my account' }).click();
  const dialog = page.getByRole('alertdialog', { name: 'Delete your account?' });
  const confirm = dialog.getByRole('button', { name: 'Delete my account' });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel('Type DELETE').fill('DELETE');
  await confirm.click();
  await expect(
    page.getByText('Your account and all its bills and photos were deleted.'),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: 'Try it now' })).toBeVisible();

  // Nothing comes back after a reload.
  await page.reload();
  await expect(page.getByRole('button', { name: 'Try it now' })).toBeVisible();
  await page.goto('/bills');
  await expect(page.getByRole('heading', { name: 'Bills', level: 1 })).toHaveCount(0);
});
