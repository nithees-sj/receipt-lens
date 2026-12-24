import type { Adjustment, Bill, BillSummary, Category, Item, Reason } from '../api/types';
import {
  checkLines,
  SAMPLE_ANSWERS,
  sampleBill,
  sampleById,
  type SampleAnswer,
} from '../fixtures/sampleBill';
import samples from '../fixtures/samples.json';
import { addDays, todayInIndia } from '../lib/dates';

/**
 * The in-memory data behind mock mode. A scenario picks what is in it, so
 * every screen state can be reviewed (and screenshotted) without a backend.
 * Nothing here ships in a real build: main.tsx only imports mocks in mock mode.
 */

export const SCENARIOS = [
  'guest',
  'empty',
  'states',
  'long',
  'error',
  'loading',
  'limit',
  'slow',
  'upload-stops',
  'measured',
  'guests-full',
] as const;
export type Scenario = (typeof SCENARIOS)[number];

export interface Store {
  scenario: Scenario;
  bills: Bill[];
  /** SHA-256 of each uploaded original, by bill. */
  hashes: Map<string, string>;
  photos: Map<string, Blob>;
  readsUsed: number;
  readLimit: number;
  guestSince: string;
  latencies: number[];
  nextId: number;
}

export type EdgeAnswer = (typeof samples.edge)[number];
export const EDGE_ANSWERS: readonly EdgeAnswer[] = samples.edge;

const HOUR = 3_600_000;

export function newId(store: Store): string {
  store.nextId += 1;
  return `b${String(store.nextId).padStart(4, '0')}`;
}

/** An ISO timestamp for a time on an IST calendar day. */
export function at(day: string, hour: number, minute = 0): string {
  return new Date(
    `${day}T${String(hour).padStart(2, '0')}:${String(minute).padStart(2, '0')}:00+05:30`,
  ).toISOString();
}

export function summary(bill: Bill): BillSummary {
  return {
    billId: bill.billId,
    state: bill.state,
    version: bill.version,
    shopName: bill.shopName,
    billDate: bill.billDate,
    effectiveDate: bill.effectiveDate,
    currency: bill.currency,
    totalMinor: bill.totalMinor,
    category: bill.category,
    source: bill.source,
    reasons: bill.reasons,
    createdAt: bill.createdAt,
    updatedAt: bill.updatedAt,
  };
}

/** A bill with nothing read yet, as POST /bills creates it. */
export function blankBill(billId: string, createdAt: string, source: Bill['source']): Bill {
  return {
    billId,
    state: 'uploading',
    version: 1,
    shopName: null,
    billDate: null,
    billDateRaw: null,
    effectiveDate: todayInIndia(new Date(createdAt)),
    currency: 'INR',
    totalMinor: null,
    category: null,
    categorySource: null,
    source,
    reasons: [],
    items: [],
    adjustments: [],
    check: null,
    repeatOf: null,
    quality: [],
    reading: null,
    failure: null,
    retriesLeft: 2,
    photoUrl: null,
    createdAt,
    updatedAt: createdAt,
  };
}

/** Re-run the checks the backend runs after a read or a correction. */
export function recheck(bill: Bill, today = todayInIndia()): Bill {
  const reasons: Reason[] = bill.reasons.filter(
    (r) => r === 'possible_repeat' || r === 'two_bills' || r === 'currency_unclear',
  );
  const check =
    bill.totalMinor === null ? null : checkLines({ ...bill, totalMinor: bill.totalMinor });
  if (bill.totalMinor === null) reasons.push('total_unreadable');
  if (check && !check.matched && !bill.check?.acceptedByPerson) reasons.push('total_mismatch');
  if (check && bill.check?.acceptedByPerson) check.acceptedByPerson = true;
  if (!bill.billDate) reasons.push(bill.billDateRaw ? 'date_ambiguous' : 'date_missing');
  else if (bill.billDate > today) reasons.push('date_future');
  return {
    ...bill,
    check,
    reasons,
    state: reasons.length === 0 ? 'done' : 'needs_check',
    effectiveDate: bill.billDate ?? todayInIndia(new Date(bill.createdAt)),
  };
}

function scaled(sample: SampleAnswer, factor: number): SampleAnswer {
  return {
    ...sample,
    items: sample.items.map((line) => ({ ...line, amountMinor: line.amountMinor * factor })),
    adjustments: sample.adjustments.map((a) => ({ ...a, amountMinor: a.amountMinor * factor })),
    totalMinor: sample.totalMinor * factor,
  };
}

function seedSamples(store: Store): void {
  const guests = SAMPLE_ANSWERS.filter((s) => s.set === 'guest');
  store.bills = guests.map((sample, index) =>
    sampleBill(
      sample,
      newId(store),
      new Date(Date.parse(store.guestSince) + index * 1000).toISOString(),
    ),
  );
}

function readBill(
  store: Store,
  sample: SampleAnswer,
  created: string,
  change: Partial<Bill> = {},
): Bill {
  const bill = sampleBill(sample, newId(store), created);
  return {
    ...bill,
    source: 'upload',
    reading: {
      modelId: 'mock-reader',
      promptVersion: 'mock',
      inputTokens: 0,
      outputTokens: 0,
      latencyMs: 0,
      attempts: 1,
      readAt: created,
    },
    ...change,
  };
}

function seedStates(store: Store): void {
  const today = todayInIndia();
  const now = new Date().toISOString();
  const edge = (index: number): string => `/${EDGE_ANSWERS[index]?.photo ?? ''}`;
  const first = sampleById('guest-01');
  const original = readBill(store, first, at(addDays(today, -3), 19, 10));
  const repeat = readBill(store, first, at(addDays(today, -1), 9, 40), {
    state: 'needs_check',
    reasons: ['possible_repeat'],
    repeatOf: { billId: original.billId, shopName: original.shopName, billDate: original.billDate },
  });
  const accepted = readBill(store, sampleById('guest-04'), at(addDays(today, -6), 17, 5));
  store.bills = [
    { ...blankBill(newId(store), now, 'upload') },
    { ...blankBill(newId(store), now, 'upload'), state: 'waiting' },
    {
      ...blankBill(newId(store), now, 'sample_photo'),
      state: 'reading',
      photoUrl: `/${sampleById('try-02').photo}`,
    },
    readBill(store, sampleById('try-01'), at(today, 11, 20)),
    readBill(store, sampleById('guest-04'), at(addDays(today, -1), 18, 30)),
    repeat,
    {
      ...readBill(store, sampleById('try-03'), at(addDays(today, -2), 21, 0)),
      state: 'needs_check',
      billDate: null,
      billDateRaw: '04/25/2026',
      effectiveDate: addDays(today, -2),
      reasons: ['date_ambiguous'],
    },
    {
      ...blankBill(newId(store), at(addDays(today, -2), 13, 45), 'upload'),
      state: 'needs_check',
      reasons: ['two_bills'],
      photoUrl: edge(1),
      reading: original.reading,
    },
    {
      ...blankBill(newId(store), at(addDays(today, -2), 8, 15), 'upload'),
      state: 'failed',
      failure: { code: 'bad_file', message: 'This file is not a photo we can read.' },
      retriesLeft: 0,
    },
    {
      ...blankBill(newId(store), at(addDays(today, -4), 16, 0), 'upload'),
      state: 'failed',
      failure: {
        code: 'reader_busy',
        message: 'The reading service was too busy to read this bill.',
      },
      retriesLeft: 2,
      photoUrl: `/${sampleById('try-04').photo}`,
    },
    {
      ...blankBill(newId(store), at(addDays(today, -5), 10, 30), 'upload'),
      state: 'not_bill',
      photoUrl: edge(0),
      reading: original.reading,
    },
    original,
    {
      ...accepted,
      state: 'done',
      reasons: [],
      check: accepted.check ? { ...accepted.check, acceptedByPerson: true } : null,
    },
  ];
}

const LONG_NAME = 'Sri Venkateswara Super Market and General Provision Stores Private Limited';

function seedLong(store: Store): void {
  const today = todayInIndia();
  const bills: Bill[] = [];
  const pool = SAMPLE_ANSWERS.filter((s) => s.sampleId !== 'guest-04');
  for (let index = 0; index < 64; index += 1) {
    const sample = pool[index % pool.length];
    if (!sample) continue;
    const day = addDays(today, -Math.floor(index * 6.5));
    const factor = 1 + (index % 5);
    const bill = readBill(
      store,
      { ...scaled(sample, factor), billDate: day },
      at(day, 9 + (index % 11), index % 60),
    );
    bills.push(index % 9 === 0 ? { ...bill, shopName: LONG_NAME } : bill);
  }
  const huge = scaled(sampleById('guest-06'), -1000);
  bills.unshift(
    readBill(
      store,
      { ...huge, shopName: `${LONG_NAME} (Head Office Showroom)`, billDate: today },
      at(today, 12),
    ),
  );
  store.bills = bills;
}

const SEEDERS: Partial<Record<Scenario, (store: Store) => void>> = {
  guest: seedSamples,
  limit: seedSamples,
  slow: seedSamples,
  'upload-stops': seedSamples,
  measured: seedSamples,
  'guests-full': seedSamples,
  error: seedSamples,
  loading: seedSamples,
  states: seedStates,
  long: seedLong,
};

export function createStore(scenario: Scenario): Store {
  const store: Store = {
    scenario,
    bills: [],
    hashes: new Map(),
    photos: new Map(),
    readsUsed: scenario === 'limit' ? 3 : 0,
    readLimit: 3,
    guestSince: new Date(Date.now() - 2 * HOUR).toISOString(),
    latencies: [],
    nextId: 0,
  };
  SEEDERS[scenario]?.(store);
  return store;
}

/** A new guest starts with the eight sample bills, as the backend seeds them. */
export function resetForGuest(store: Store): void {
  store.guestSince = new Date().toISOString();
  store.readsUsed = store.scenario === 'limit' ? 3 : 0;
  store.readLimit = 3;
  store.hashes.clear();
  seedSamples(store);
}

export function sortNewestFirst(bills: readonly Bill[]): Bill[] {
  return [...bills].sort(
    (a, b) =>
      b.effectiveDate.localeCompare(a.effectiveDate) || b.createdAt.localeCompare(a.createdAt),
  );
}

/** The answer the mock reader gives for a photo it does not know. */
export function unknownPhotoAnswer(): Pick<
  Bill,
  'shopName' | 'category' | 'items' | 'adjustments' | 'totalMinor'
> {
  const items: Item[] = [
    { description: 'The mock reader only knows the sample photos', quantity: null, amountMinor: 0 },
  ];
  const adjustments: Adjustment[] = [];
  const category: Category = 'Other';
  return { shopName: 'Mock reader: unknown photo', category, items, adjustments, totalMinor: 0 };
}
