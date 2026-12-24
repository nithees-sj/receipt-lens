import { formatMoney } from '../lib/money';

interface MoneyProps {
  minor: number | null;
  currency: string;
  className?: string;
}

/** An amount in tabular digits. A missing amount is shown as a dash and read as "not read". */
export function Money({ minor, currency, className }: MoneyProps) {
  const classes = ['numbers', className].filter(Boolean).join(' ');
  if (minor === null) {
    return (
      <span className={classes}>
        <span aria-hidden="true">—</span>
        <span className="visually-hidden">Total not read</span>
      </span>
    );
  }
  const text = formatMoney(minor, currency);
  // Screen readers skip the typographic minus sign, so say "minus" for refunds.
  const spoken = minor < 0 ? `minus ${formatMoney(-minor, currency)}` : undefined;
  return (
    <span className={classes} aria-label={spoken}>
      {text}
    </span>
  );
}
