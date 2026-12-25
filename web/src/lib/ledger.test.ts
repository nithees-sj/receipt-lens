import { describe, expect, it } from 'vitest';
import type { BillSummary } from '../api/types';
import { groupByDay } from './ledger';

const bill = (billId: string, effectiveDate: string): BillSummary =>
  ({ billId, effectiveDate }) as BillSummary;

describe('groupByDay', () => {
  it('puts the newest day first even when a bill moved to an older date after it arrived', () => {
    // An upload listed under today, then read: its printed date is older than the next bill's.
    const groups = groupByDay([
      bill('01K3', '2026-12-19'),
      bill('01K1', '2026-12-21'),
      bill('01K2', '2026-12-20'),
    ]);
    expect(groups.map(([day]) => day)).toEqual(['2026-12-21', '2026-12-20', '2026-12-19']);
  });

  it('lists the most recently added bill first within a day', () => {
    const groups = groupByDay([bill('01K1', '2026-12-21'), bill('01K2', '2026-12-21')]);
    expect(groups).toHaveLength(1);
    const day = groups[0]?.[1] ?? [];
    expect(day.map((b) => b.billId)).toEqual(['01K2', '01K1']);
  });

  it('gives nothing for no bills', () => {
    expect(groupByDay([])).toEqual([]);
  });
});
