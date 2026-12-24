import type { CSSProperties } from 'react';
import { Link } from 'react-aria-components';
import type { BillSummary } from '../api/types';
import { formatDayHeading } from '../lib/dates';
import { billName, STATES } from '../lib/states';
import styles from './BillRow.module.css';
import { Money } from './Money';
import { StateLabel } from './StateLabel';

interface BillRowProps {
  bill: BillSummary;
  selected: boolean;
  percent: number | null;
}

/** One line of the ledger: shop, category, state in words, and total. */
export function BillRow({ bill, selected, percent }: BillRowProps) {
  const progress = percent !== null ? ({ width: `${String(percent)}%` } as CSSProperties) : null;
  return (
    <li>
      <Link
        href={`/bills/${bill.billId}`}
        className={styles.row}
        data-paper={STATES[bill.state].paper}
        aria-current={selected ? 'page' : undefined}
      >
        <span className={[styles.shop, !bill.shopName && styles.missing].filter(Boolean).join(' ')}>
          {billName(bill)}
          {bill.source === 'sample' && <span className={styles.sample}>Sample</span>}
        </span>
        <Money minor={bill.totalMinor} currency={bill.currency} className={styles.amount} />
        <span className={styles.meta}>
          {bill.category && <span>{bill.category}</span>}
          <StateLabel state={bill.state} percent={percent} />
        </span>
        {progress && (
          <span className={styles.progress} aria-hidden="true">
            <span style={progress} />
          </span>
        )}
      </Link>
    </li>
  );
}

interface DayGroupProps {
  date: string;
  bills: BillSummary[];
  selectedId: string | null;
  percentFor: (billId: string) => number | null;
}

export function DayGroup({ date, bills, selectedId, percentFor }: DayGroupProps) {
  const heading = formatDayHeading(date);
  return (
    <section className={styles.group} aria-label={heading}>
      <h2 className={styles.day}>{heading}</h2>
      <ul className={styles.rows}>
        {bills.map((bill) => (
          <BillRow
            key={bill.billId}
            bill={bill}
            selected={bill.billId === selectedId}
            percent={percentFor(bill.billId)}
          />
        ))}
      </ul>
    </section>
  );
}
