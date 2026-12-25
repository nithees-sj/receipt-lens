import type { CSSProperties, ReactNode } from 'react';
import { Button } from './Button';
import styles from './Feedback.module.css';
import { Icon, type IconName } from './Icon';

interface PanelProps {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}

/** What to show when a list has nothing in it yet. */
export function EmptyState({ title, children, action }: PanelProps) {
  return (
    <section className={styles.panel} aria-label={title}>
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </section>
  );
}

interface ErrorStateProps {
  title: string;
  message: string;
  onRetry?: () => void;
  /** 1 when the error is all the page shows. */
  level?: 1 | 2;
}

/** A failed load: what happened, and a way to try again. */
export function ErrorState({ title, message, onRetry, level = 2 }: ErrorStateProps) {
  const Heading = level === 1 ? 'h1' : 'h2';
  return (
    <section className={styles.panel} role="alert">
      <Heading>{title}</Heading>
      <p>{message}</p>
      {onRetry && (
        <Button variant="secondary" icon="retry" onPress={onRetry}>
          Try again
        </Button>
      )}
    </section>
  );
}

interface BannerProps {
  icon?: IconName;
  tone?: 'note' | 'problem';
  children: ReactNode;
  action?: ReactNode;
  /** Status banners are announced politely; problems interrupt. */
  live?: boolean;
}

export function Banner({
  icon = 'info',
  tone = 'note',
  children,
  action,
  live = true,
}: BannerProps) {
  const role = live ? (tone === 'problem' ? 'alert' : 'status') : undefined;
  return (
    <div
      className={[styles.banner, tone === 'problem' && styles.problem].filter(Boolean).join(' ')}
      role={role}
    >
      <Icon name={icon} />
      <p>{children}</p>
      {action}
    </div>
  );
}

/** A grey placeholder bar shown while something loads. Width is a share of the line. */
/** A loading placeholder. `inline` sits inside a line of text, so the line keeps its height. */
export function Skeleton({
  width = '100%',
  height,
  inline = false,
}: {
  width?: string;
  height?: string;
  inline?: boolean;
}) {
  const style: CSSProperties = { width, ...(height ? { height } : {}) };
  const className = inline ? `${styles.skeleton} ${styles.inline}` : styles.skeleton;
  return <span className={className} style={style} aria-hidden="true" />;
}
