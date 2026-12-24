import type { BillState } from '../api/types';
import { STATES } from '../lib/states';
import { Icon, type IconName } from './Icon';
import styles from './StateLabel.module.css';

const ICONS: Readonly<Record<BillState, IconName>> = {
  uploading: 'upload',
  waiting: 'clock',
  reading: 'reading',
  done: 'check',
  needs_check: 'alert',
  failed: 'cross',
  not_bill: 'notBill',
};

interface StateLabelProps {
  state: BillState;
  /** Upload progress, shown while the photo is still being sent. */
  percent?: number | null;
}

/** The state in words with its own icon, so colour is never the only sign. */
export function StateLabel({ state, percent }: StateLabelProps) {
  const label =
    state === 'uploading' && percent !== null && percent !== undefined
      ? `Uploading ${String(percent)}%`
      : STATES[state].label;
  return (
    <span
      className={[styles.label, state === 'not_bill' && styles.muted].filter(Boolean).join(' ')}
    >
      <Icon name={ICONS[state]} size={18} />
      {label}
    </span>
  );
}
