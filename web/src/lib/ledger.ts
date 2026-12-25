import type { BillSummary } from '../api/types';

/**
 * Bills grouped by their date, newest day first; within a day, the newest added first (bill IDs
 * are ULIDs, so they sort by time). The API sends bills in this order, but a bill's date can
 * change after it arrives: an upload shows under today until it is read, then moves to the date
 * printed on it.
 */
export function groupByDay(bills: readonly BillSummary[]): [string, BillSummary[]][] {
  const groups = new Map<string, BillSummary[]>();
  for (const bill of bills) {
    const list = groups.get(bill.effectiveDate) ?? [];
    list.push(bill);
    groups.set(bill.effectiveDate, list);
  }
  const newestFirst = (a: string, b: string): number => (a < b ? 1 : a > b ? -1 : 0);
  return [...groups.entries()]
    .sort(([a], [b]) => newestFirst(a, b))
    .map(([day, list]) => [day, list.sort((a, b) => newestFirst(a.billId, b.billId))]);
}
