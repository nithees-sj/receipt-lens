import type { Adjustment, Bill, Category, TaxMode } from '../api/types';
import samples from './samples.json';

/** One known answer from the sample generator (tests/bills/generate.py). */
export type SampleAnswer = (typeof samples.samples)[number];

export const SAMPLE_ANSWERS: readonly SampleAnswer[] = samples.samples;

const ALLOWANCE_MINOR = 100;

interface Lines {
  items: readonly { amountMinor: number }[];
  adjustments: readonly { kind: string; amountMinor: number }[];
  totalMinor: number;
}

/**
 * Work out the total check the same way the backend does, so the start page
 * and the mock data can show a real clean copy without a server.
 */
export function checkLines(sample: Lines): NonNullable<Bill['check']> {
  const sum = (kind: Adjustment['kind']): number =>
    sample.adjustments
      .filter((a) => a.kind === kind)
      .reduce((total, a) => total + a.amountMinor, 0);
  const items = sample.items.reduce((total, item) => total + item.amountMinor, 0);
  const base = items + sum('charge') - sum('discount') + sum('round_off');
  const added = base + sum('tax');
  const options: [TaxMode, number][] =
    sum('tax') === 0
      ? [['none', base]]
      : [
          ['added', added],
          ['included', base],
        ];
  const [mode, expected] = options.reduce((best, option) =>
    Math.abs(sample.totalMinor - option[1]) < Math.abs(sample.totalMinor - best[1]) ? option : best,
  );
  const difference = sample.totalMinor - expected;
  return {
    matched: Math.abs(difference) <= ALLOWANCE_MINOR,
    taxMode: mode,
    itemsMinor: items,
    expectedMinor: expected,
    differenceMinor: difference,
    acceptedByPerson: false,
  };
}

/** A finished bill built from a sample's known answer. */
export function sampleBill(sample: SampleAnswer, billId: string, createdAt: string): Bill {
  const check = checkLines(sample);
  return {
    billId,
    state: check.matched ? 'done' : 'needs_check',
    version: 1,
    shopName: sample.shopName,
    billDate: sample.billDate,
    billDateRaw: sample.billDateRaw,
    effectiveDate: sample.billDate,
    currency: sample.currency,
    totalMinor: sample.totalMinor,
    category: sample.category as Category,
    categorySource: 'ai',
    source: 'sample',
    reasons: check.matched ? [] : ['total_mismatch'],
    items: sample.items,
    adjustments: sample.adjustments as Adjustment[],
    check,
    repeatOf: null,
    quality: [],
    reading: null,
    failure: null,
    retriesLeft: 0,
    photoUrl: `/${sample.photo}`,
    createdAt,
    updatedAt: createdAt,
  };
}

export function sampleById(sampleId: string): SampleAnswer {
  const sample = SAMPLE_ANSWERS.find((s) => s.sampleId === sampleId);
  if (!sample) throw new Error(`Unknown sample ${sampleId}`);
  return sample;
}
