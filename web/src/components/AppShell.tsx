import type { ReactNode } from 'react';
import { Link } from 'react-aria-components';
import { useLocation } from 'react-router';
import { useMe } from '../api/queries';
import { config } from '../app/config';
import { useSession } from '../auth/useSession';
import { useOnline } from '../hooks/useOnline';
import styles from './AppShell.module.css';
import { Banner } from './Feedback';
import { Icon, type IconName } from './Icon';
import { AddBillsMenu } from './UploadMenu';

interface NavItem {
  href: string;
  label: string;
  icon: IconName;
}

const MEMBER_NAV: readonly NavItem[] = [
  { href: '/bills', label: 'Bills', icon: 'receipt' },
  { href: '/spending', label: 'Spending', icon: 'chart' },
  { href: '/behind-the-scenes', label: 'Behind the scenes', icon: 'info' },
];

function useCurrent(): (href: string) => 'page' | undefined {
  const { pathname } = useLocation();
  return (href) => (pathname === href || pathname.startsWith(`${href}/`) ? 'page' : undefined);
}

function ReadsLeft() {
  const { data } = useMe();
  if (!data) return null;
  const left = Math.max(0, data.reads.limit - data.reads.used);
  const who = data.isGuest ? 'Guest' : 'Signed in';
  const period = data.isGuest ? '' : ' today';
  return (
    <span className={styles.who}>
      <span className={styles.hideOnPhone}>{who} · </span>
      {left} {left === 1 ? 'read' : 'reads'} left
      <span className={styles.hideOnPhone}>{period}</span>
    </span>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { status } = useSession();
  const online = useOnline();
  const current = useCurrent();
  const signedIn = status === 'signed-in';

  return (
    <div className={[styles.shell, signedIn && styles.signedIn].filter(Boolean).join(' ')}>
      <a className={styles.skip} href="#main">
        Skip to main content
      </a>
      <header className={styles.header}>
        <Link href={signedIn ? '/bills' : '/'} className={styles.brand}>
          <Icon name="receipt" size={24} />
          Receipt Lens
        </Link>
        <nav className={styles.nav} aria-label="Main">
          {(signedIn ? MEMBER_NAV : MEMBER_NAV.slice(2)).map((item) => (
            <Link
              key={item.href}
              href={item.href}
              className={styles.navLink}
              aria-current={current(item.href)}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className={styles.end}>
          {signedIn ? (
            <>
              <ReadsLeft />
              <Link
                href="/account"
                className={`${styles.navLink} ${styles.hideOnPhone}`}
                aria-current={current('/account')}
              >
                Account
              </Link>
            </>
          ) : (
            <Link href="/sign-in" className={styles.navLink} aria-current={current('/sign-in')}>
              Sign in
            </Link>
          )}
        </div>
      </header>
      <div className={styles.offline} hidden={online}>
        <Banner icon="offline" tone="problem">
          You are offline. Photos will upload when you are back online.
        </Banner>
      </div>
      <main id="main" className={styles.main} tabIndex={-1}>
        {children}
      </main>
      <footer className={styles.footer}>
        <Link href="/privacy">Privacy</Link>
        <Link href="/behind-the-scenes">Behind the scenes</Link>
        {config.sourceUrl && <Link href={config.sourceUrl}>Source code</Link>}
      </footer>
      {signedIn && (
        <nav className={styles.tabs} aria-label="Main">
          <Link href="/bills" className={styles.tab} aria-current={current('/bills')}>
            <Icon name="receipt" />
            Bills
          </Link>
          <AddBillsMenu className={`${styles.tab} ${styles.tabAdd}`} />
          <Link href="/spending" className={styles.tab} aria-current={current('/spending')}>
            <Icon name="chart" />
            Spending
          </Link>
          <Link href="/account" className={styles.tab} aria-current={current('/account')}>
            <Icon name="person" />
            Account
          </Link>
        </nav>
      )}
    </div>
  );
}
