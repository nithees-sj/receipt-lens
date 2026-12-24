import type { CSSProperties } from 'react';
import { formatMoney } from '../lib/money';
import { Icon } from './Icon';
import styles from './Stamp.module.css';

interface StampProps {
  addsUp: boolean;
  differenceMinor: number;
  currency: string;
  accepted?: boolean;
  /** Land with a thump after this delay; leave out to show it at rest. */
  landAfterMs?: number | null;
}

/** "Adds up" in green, or "Off by ₹12.00" when the lines and the total disagree. */
export function Stamp({
  addsUp,
  differenceMinor,
  currency,
  accepted = false,
  landAfterMs = null,
}: StampProps) {
  const animated = landAfterMs !== null;
  const style = animated
    ? ({ '--stamp-delay': `${String(landAfterMs)}ms` } as CSSProperties)
    : undefined;
  const classes = [styles.stamp, addsUp ? styles.addsUp : styles.off, animated && styles.land]
    .filter(Boolean)
    .join(' ');
  return (
    <span className={classes} style={style}>
      {addsUp ? (
        <>
          <Icon name="check" size={20} />
          Adds up
        </>
      ) : (
        <>
          Off by {formatMoney(Math.abs(differenceMinor), currency)}
          {accepted && <span className={styles.note}>· accepted</span>}
        </>
      )}
    </span>
  );
}
