import type { Page } from '@playwright/test';

/**
 * Every screen and state the design review covers. Each one opens the mock
 * build with a scenario (the data) and a session (who is signed in), then
 * optionally does something on the page to reach the state.
 */
export interface ScreenState {
  name: string;
  path: string;
  scenario?: string;
  session?: 'guest' | 'member';
  /** Set the browser offline before the action. */
  offline?: boolean;
  act?: (page: Page) => Promise<void>;
  /** States that only make sense on one layout. */
  only?: 'phone' | 'desktop';
}

async function addSamplePhoto(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Add bills' }).first().click();
  await page.getByRole('menuitem', { name: 'Use a sample photo' }).click();
  await page.getByRole('dialog').getByRole('button').first().click();
}

async function waitForError(page: Page): Promise<void> {
  await page
    .getByText(/could not/i)
    .first()
    .waitFor({ timeout: 15_000 });
}

// Bill ids follow the order the mock store creates them in (src/mocks/store.ts).
const GUEST = {
  done: 'b0002',
  mismatch: 'b0004',
  refund: 'b0006',
  foreign: 'b0007',
  taxIncluded: 'b0001',
};
const STATES = {
  repeat: 'b0002',
  reading: 'b0006',
  dateAmbiguous: 'b0009',
  twoBills: 'b0010',
  failedFile: 'b0011',
  failedBusy: 'b0012',
  notBill: 'b0013',
  accepted: 'b0003',
};

export const SCREEN_STATES: ScreenState[] = [
  { name: 'start', path: '/' },
  {
    name: 'start-guests-full',
    path: '/',
    scenario: 'guests-full',
    act: async (page) => {
      await page.getByRole('button', { name: 'Try it now' }).click();
      await page.getByRole('alert').waitFor();
    },
  },
  { name: 'sign-in', path: '/sign-in' },
  {
    name: 'sign-in-wrong-password',
    path: '/sign-in',
    act: async (page) => {
      await page.getByLabel('Email').fill('member@example.com');
      await page.getByLabel('Password').fill('wrong-password');
      await page.getByRole('button', { name: 'Sign in' }).last().click();
      await page.getByRole('alert').waitFor();
    },
  },
  { name: 'sign-up', path: '/sign-up' },
  { name: 'sign-up-confirm', path: '/sign-up?step=confirm&email=member%40example.com' },
  { name: 'forgot-password', path: '/forgot-password' },

  { name: 'bills-guest', path: '/bills', session: 'guest' },
  { name: 'bills-open', path: `/bills/${GUEST.done}`, session: 'guest', only: 'desktop' },
  { name: 'bills-empty', path: '/bills', scenario: 'empty', session: 'member' },
  { name: 'bills-every-state', path: '/bills', scenario: 'states', session: 'member' },
  { name: 'bills-long', path: '/bills', scenario: 'long', session: 'member' },
  { name: 'bills-no-match', path: '/bills?q=zzz', session: 'guest' },
  {
    name: 'bills-error',
    path: '/bills',
    scenario: 'error',
    session: 'guest',
    act: waitForError,
  },
  { name: 'bills-loading', path: '/bills', scenario: 'loading', session: 'guest' },
  { name: 'bills-offline', path: '/bills', session: 'guest', offline: true },
  {
    name: 'add-menu',
    path: '/bills',
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: 'Add bills' }).first().click();
      await page.getByRole('menu').waitFor();
    },
  },
  {
    name: 'sample-picker',
    path: '/bills',
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: 'Add bills' }).first().click();
      await page.getByRole('menuitem', { name: 'Use a sample photo' }).click();
      await page.getByRole('dialog').waitFor();
      await page.waitForLoadState('networkidle');
    },
  },
  {
    name: 'upload-in-progress',
    path: '/bills',
    scenario: 'slow',
    session: 'guest',
    act: async (page) => {
      await addSamplePhoto(page);
      // Once the photo has a bill, it shows as a new row in the list with its progress.
      await page.getByText('New bill').first().waitFor({ timeout: 20_000 });
    },
  },
  {
    name: 'upload-read',
    path: '/bills',
    session: 'guest',
    act: async (page) => {
      await addSamplePhoto(page);
      await page.getByText('Nandini Fruits and Vegetables').first().waitFor({ timeout: 20_000 });
    },
  },
  {
    name: 'upload-limit',
    path: '/bills',
    scenario: 'limit',
    session: 'guest',
    act: async (page) => {
      await addSamplePhoto(page);
      await page
        .getByRole('alert')
        .filter({ hasText: /free reads/ })
        .waitFor({ timeout: 20_000 });
    },
  },
  {
    name: 'upload-stops',
    path: '/bills',
    scenario: 'upload-stops',
    session: 'guest',
    act: async (page) => {
      await addSamplePhoto(page);
      await page
        .getByText(/keeps stopping/)
        .first()
        .waitFor();
    },
  },

  { name: 'bill-done', path: `/bills/${GUEST.done}`, session: 'guest' },
  { name: 'bill-tax-included', path: `/bills/${GUEST.taxIncluded}`, session: 'guest' },
  { name: 'bill-mismatch', path: `/bills/${GUEST.mismatch}`, session: 'guest' },
  { name: 'bill-refund', path: `/bills/${GUEST.refund}`, session: 'guest' },
  { name: 'bill-foreign', path: `/bills/${GUEST.foreign}`, session: 'guest' },
  { name: 'bill-reading', path: `/bills/${STATES.reading}`, scenario: 'states', session: 'member' },
  { name: 'bill-repeat', path: `/bills/${STATES.repeat}`, scenario: 'states', session: 'member' },
  {
    name: 'bill-date-ambiguous',
    path: `/bills/${STATES.dateAmbiguous}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-two-bills',
    path: `/bills/${STATES.twoBills}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-failed-file',
    path: `/bills/${STATES.failedFile}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-failed-retry',
    path: `/bills/${STATES.failedBusy}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-not-a-bill',
    path: `/bills/${STATES.notBill}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-accepted',
    path: `/bills/${STATES.accepted}`,
    scenario: 'states',
    session: 'member',
  },
  {
    name: 'bill-editing',
    path: `/bills/${GUEST.mismatch}`,
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: 'Correct details' }).click();
      await page.getByRole('button', { name: 'Save changes' }).waitFor();
    },
  },
  {
    name: 'bill-delete-dialog',
    path: `/bills/${GUEST.done}`,
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: 'Delete' }).click();
      await page.getByRole('alertdialog').waitFor();
    },
  },
  {
    name: 'bill-zoomed',
    path: `/bills/${GUEST.done}`,
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: 'Zoom in' }).click();
      await page.getByRole('button', { name: 'Zoom in' }).click();
    },
  },
  { name: 'bill-missing', path: '/bills/b9999', session: 'guest' },

  { name: 'spending', path: '/spending', session: 'guest' },
  { name: 'spending-long', path: '/spending', scenario: 'long', session: 'member' },
  { name: 'spending-empty', path: '/spending', scenario: 'empty', session: 'member' },
  {
    name: 'spending-error',
    path: '/spending',
    scenario: 'error',
    session: 'guest',
    act: waitForError,
  },
  {
    name: 'spending-table',
    path: '/spending',
    session: 'guest',
    act: async (page) => {
      await page.getByRole('button', { name: /Show as a table/ }).click();
    },
  },

  { name: 'behind-the-scenes', path: '/behind-the-scenes' },
  { name: 'behind-the-scenes-measured', path: '/behind-the-scenes', scenario: 'measured' },
  { name: 'account-guest', path: '/account', session: 'guest' },
  { name: 'account-member', path: '/account', session: 'member' },
  {
    name: 'account-delete-dialog',
    path: '/account',
    session: 'member',
    act: async (page) => {
      await page.getByRole('button', { name: /Delete my account/ }).click();
      await page.getByRole('alertdialog').waitFor();
    },
  },
  { name: 'privacy', path: '/privacy' },
  { name: 'not-found', path: '/no-such-page' },
];

/** Open the mock build at a state: its scenario, session and path, then its action. */
export async function open(page: Page, state: ScreenState): Promise<void> {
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
