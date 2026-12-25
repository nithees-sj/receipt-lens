import type { BillState, BillSummary, Reason } from '../api/types';

export type PaperColour = 'white' | 'yellow' | 'pink';

interface StateInfo {
  label: string;
  paper: PaperColour;
  finished: boolean;
}

/** Paper colour follows the carbon-copy book: white done, yellow in progress, pink needs you. */
export const STATES: Readonly<Record<BillState, StateInfo>> = {
  uploading: { label: 'Uploading', paper: 'yellow', finished: false },
  waiting: { label: 'Waiting', paper: 'yellow', finished: false },
  reading: { label: 'Reading', paper: 'yellow', finished: false },
  done: { label: 'Done', paper: 'white', finished: true },
  needs_check: { label: 'Needs your check', paper: 'pink', finished: true },
  failed: { label: 'Failed', paper: 'pink', finished: true },
  not_bill: { label: 'Not a bill', paper: 'white', finished: true },
};

export const STATE_ORDER: readonly BillState[] = [
  'needs_check',
  'failed',
  'uploading',
  'waiting',
  'reading',
  'done',
  'not_bill',
];

export function isUnfinished(state: BillState): boolean {
  return !STATES[state].finished;
}

/** What each reason means for the person, and what they can do about it. */
export const REASONS: Readonly<Record<Reason, string>> = {
  total_mismatch: 'The lines do not add up to the printed total.',
  date_missing: 'We could not find a date on this bill. Add the date.',
  date_future: 'The date on this bill is in the future. Check the date.',
  date_ambiguous: 'The date is not a real day when read as day/month/year. Check the date.',
  total_unreadable: 'We could not read the total. Type it in, or add a clearer photo.',
  amount_unreadable:
    'We could not read the amount on every line. Check the lines against the photo.',
  two_bills: 'This photo seems to show two bills. Add a photo of each bill on its own.',
  possible_repeat: 'This looks like a repeat of another bill.',
  currency_unclear: 'We could not tell which currency this bill uses. Choose the currency.',
};

const UNNAMED: Readonly<Partial<Record<BillState, string>>> = {
  uploading: 'New bill',
  waiting: 'New bill',
  reading: 'New bill',
  failed: 'Bill not read',
  not_bill: 'Not a bill',
};

/** The name to show for a bill, even before or without a shop name being read. */
export function billName(bill: Pick<BillSummary, 'shopName' | 'state'>): string {
  return bill.shopName ?? UNNAMED[bill.state] ?? 'Shop name not read';
}
