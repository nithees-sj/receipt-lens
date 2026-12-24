import type { CSSProperties, ReactNode } from 'react';
import type { Bill } from '../api/types';
import { formatShortDate } from '../lib/dates';
import { formatMoney } from '../lib/money';
import { STATES } from '../lib/states';
import styles from './CleanCopy.module.css';
import { Stamp } from './Stamp';

/** All lines together must print within this time, so the effect stays under a second. */
const PRINT_BUDGET_MS = 700;
const MAX_STEP_MS = 45;

interface CleanCopyProps {
  bill: Bill;
  /** Print the lines one by one and land the stamp, the first time a bill is read. */
  printing?: boolean;
}

function order(index: number): CSSProperties {
  return { '--i': index } as CSSProperties;
}

/** The bill set like a real printed bill, with the total check stamped beside the total. */
export function CleanCopy({ bill, printing = false }: CleanCopyProps) {
  const { check, currency } = bill;
  const taxIncluded = check?.taxMode === 'included';
  const counted = bill.adjustments.filter((a) => !(taxIncluded && a.kind === 'tax'));
  const includedTax = taxIncluded ? bill.adjustments.filter((a) => a.kind === 'tax') : [];

  let index = 0;
  const next = (): CSSProperties => order(index++);
  const rows: ReactNode[] = [];

  const head = (
    <div className={styles.head} style={next()}>
      <span className={[styles.shop, !bill.shopName && styles.missing].filter(Boolean).join(' ')}>
        {bill.shopName ?? 'Shop name not read'}
      </span>
      <span className={!bill.billDate ? styles.missing : undefined}>
        {bill.billDate ? formatShortDate(bill.billDate) : 'No date found'}
      </span>
    </div>
  );

  const firstRuleStyle = next();
  for (const [position, item] of bill.items.entries()) {
    rows.push(
      <li key={`item-${String(position)}`} className={styles.line} style={next()}>
        <span>
          {item.description}
          {item.quantity && item.quantity !== '1' && (
            <span className={styles.quantity}> × {item.quantity}</span>
          )}
        </span>
        <span>{formatMoney(item.amountMinor, currency)}</span>
      </li>,
    );
  }

  const step = Math.min(MAX_STEP_MS, PRINT_BUDGET_MS / Math.max(1, index + counted.length + 4));
  const sheetStyle = { '--step': `${String(step)}ms` } as CSSProperties;
  const itemsRuleStyle = next();
  const subtotalStyle = next();
  const adjustmentRows = counted.map((adjustment, position) => (
    <li key={`adjustment-${String(position)}`} className={styles.line} style={next()}>
      <span>{adjustment.label}</span>
      <span>
        {formatMoney(
          adjustment.kind === 'discount' ? -adjustment.amountMinor : adjustment.amountMinor,
          currency,
        )}
      </span>
    </li>
  ));
  const doubleStyle = next();
  const totalStyle = next();
  const differenceStyle = next();
  const stampDelay = printing ? Math.round(step * index + 80) : null;
  const showDifference = check && !check.matched && check.expectedMinor !== null;

  return (
    <article
      className={[styles.sheet, printing && styles.printing].filter(Boolean).join(' ')}
      data-paper={STATES[bill.state].paper}
      style={sheetStyle}
      aria-label="Clean copy of the bill"
    >
      {head}
      <hr className={styles.rule} style={firstRuleStyle} />
      <ul className={styles.lines} aria-label="Items">
        {rows}
      </ul>
      <hr className={styles.rule} style={itemsRuleStyle} />
      <ul className={styles.lines} aria-label="Totals">
        <li className={styles.line} style={subtotalStyle}>
          <span>Items</span>
          <span>{formatMoney(check?.itemsMinor ?? 0, currency)}</span>
        </li>
        {adjustmentRows}
      </ul>
      <hr className={styles.double} style={doubleStyle} />
      <div className={styles.total} style={totalStyle}>
        <span className={styles.totalLabel}>Total</span>
        {check && bill.totalMinor !== null && check.differenceMinor !== null && (
          <span className={styles.stampSlot}>
            <Stamp
              addsUp={check.matched}
              differenceMinor={check.differenceMinor}
              currency={currency}
              accepted={check.acceptedByPerson}
              landAfterMs={stampDelay}
            />
          </span>
        )}
        <span className={styles.totalAmount}>
          {bill.totalMinor === null ? 'Not read' : formatMoney(bill.totalMinor, currency)}
        </span>
      </div>
      {showDifference && (
        <ul className={`${styles.lines} ${styles.difference}`} style={differenceStyle}>
          <li className={styles.line}>
            <span>Lines add up to</span>
            <span>{formatMoney(check.expectedMinor ?? 0, currency)}</span>
          </li>
          <li className={styles.line}>
            <span className={styles.marked}>Difference</span>
            <span className={styles.marked}>
              {formatMoney(check.differenceMinor ?? 0, currency)}
            </span>
          </li>
        </ul>
      )}
      {includedTax.length > 0 && (
        <>
          <hr className={styles.rule} />
          <ul
            className={`${styles.lines} ${styles.included}`}
            aria-label="Tax included in the prices"
          >
            <li>Tax included in the prices:</li>
            {includedTax.map((tax, position) => (
              <li key={`tax-${String(position)}`} className={styles.line}>
                <span>{tax.label}</span>
                <span>{formatMoney(tax.amountMinor, currency)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </article>
  );
}
