import { useState } from 'react';
import { Link } from 'react-aria-components';
import { useNavigate, useParams } from 'react-router';
import { apiFile } from '../api/client';
import { useSpending } from '../api/queries';
import type { CurrencySpending } from '../api/types';
import { Button } from '../components/Button';
import { CategoryBars, DayColumns } from '../components/Charts';
import { Banner, EmptyState, ErrorState, Skeleton } from '../components/Feedback';
import { addMonths, formatMonth, todayInIndia } from '../lib/dates';
import { formatMoney } from '../lib/money';
import page from './Page.module.css';
import styles from './Spending.module.css';

function changeWords(current: CurrencySpending, monthBefore: string): string {
  if (current.previousTotalMinor === null || current.previousTotalMinor === 0) {
    return `Nothing to compare with in ${formatMonth(monthBefore)}.`;
  }
  const difference = current.totalMinor - current.previousTotalMinor;
  if (difference === 0) return `The same as ${formatMonth(monthBefore)}.`;
  const amount = formatMoney(Math.abs(difference), current.currency);
  // Whole per cent is enough here and keeps the sentence short.
  const percent = Math.round((Math.abs(difference) * 100) / Math.abs(current.previousTotalMinor));
  return `${amount} ${difference > 0 ? 'more' : 'less'} than ${formatMonth(monthBefore)} (${String(percent)}%).`;
}

function useDownload(month: string) {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const download = async (): Promise<void> => {
    setBusy(true);
    setProblem(null);
    try {
      const file = await apiFile(`/spending/export?month=${month}`);
      const link = document.createElement('a');
      link.href = URL.createObjectURL(file);
      link.download = `receipt-lens-${month}.csv`;
      link.click();
      URL.revokeObjectURL(link.href);
    } catch {
      setProblem('We could not download the file. Try again.');
    } finally {
      setBusy(false);
    }
  };
  return { download, problem, busy };
}

export function Spending() {
  const params = useParams();
  const navigate = useNavigate();
  const thisMonth = todayInIndia().slice(0, 7);
  const requested = params.month && /^\d{4}-\d{2}$/.test(params.month) ? params.month : null;
  const spending = useSpending(requested);
  const month = requested ?? spending.data?.month ?? thisMonth;
  const { download, problem, busy } = useDownload(month);
  const go = (to: string): void => {
    void navigate(`/spending/${to}`);
  };

  const [main, ...others] = spending.data?.currencies ?? [];

  let body;
  if (spending.isPending) {
    body = (
      <div className={styles.section} role="status">
        <span className="visually-hidden">Loading spending</span>
        <Skeleton width="40%" height="2.5rem" />
        <Skeleton width="60%" />
        <Skeleton height="10rem" />
      </div>
    );
  } else if (spending.isError) {
    body = (
      <ErrorState
        title="We could not load your spending"
        message={spending.error.message}
        onRetry={() => void spending.refetch()}
      />
    );
  } else if (!main) {
    body = (
      <EmptyState title={`No spending in ${formatMonth(month)}`}>
        {spending.data.notCountedCount > 0
          ? 'Bills that need your check are not counted until you check them.'
          : 'Bills you add with a date in this month show up here.'}
      </EmptyState>
    );
  } else {
    body = (
      <>
        <section className={styles.summary} aria-label="Total">
          <span className={styles.big}>{formatMoney(main.totalMinor, main.currency)}</span>
          <span>
            spent in {formatMonth(month)} across {main.billCount}{' '}
            {main.billCount === 1 ? 'bill' : 'bills'}. {changeWords(main, addMonths(month, -1))}
          </span>
        </section>
        {spending.data.notCountedCount > 0 && (
          <Banner icon="alert">
            {spending.data.notCountedCount}{' '}
            {spending.data.notCountedCount === 1 ? 'bill needs' : 'bills need'} your check and{' '}
            {spending.data.notCountedCount === 1 ? 'is' : 'are'} not counted yet.{' '}
            <Link href={`/bills?month=${month}&state=needs_check`}>Show them</Link>
          </Banner>
        )}
        <div className={styles.grid}>
          <section className={styles.section} aria-labelledby="by-category">
            <h2 id="by-category">By category</h2>
            <CategoryBars rows={main.byCategory} currency={main.currency} />
          </section>
          <section className={styles.section} aria-labelledby="top-shops">
            <h2 id="top-shops">Biggest shops</h2>
            <ol className={styles.shops}>
              {main.topShops.map((shop) => (
                <li key={shop.shopName}>
                  <span className={styles.shopName}>{shop.shopName}</span>
                  <span className={`${styles.amount} numbers`}>
                    {formatMoney(shop.totalMinor, main.currency)}
                  </span>
                </li>
              ))}
            </ol>
          </section>
          <section className={`${styles.section} ${styles.wide}`} aria-labelledby="by-day">
            <h2 id="by-day">By day</h2>
            <DayColumns month={month} days={main.byDay} currency={main.currency} />
          </section>
          {others.length > 0 && (
            <section
              className={`${styles.section} ${styles.wide}`}
              aria-labelledby="other-currencies"
            >
              <h2 id="other-currencies">Other currencies</h2>
              <p className={page.muted}>These are not added to the rupee total.</p>
              <ul className={styles.other}>
                {others.map((other) => (
                  <li key={other.currency}>
                    <strong className="numbers">
                      {formatMoney(other.totalMinor, other.currency)}
                    </strong>{' '}
                    in {other.billCount} {other.billCount === 1 ? 'bill' : 'bills'}
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      </>
    );
  }

  return (
    <div className={page.page}>
      <div className={styles.head}>
        <h1>Spending</h1>
        <div className={styles.months}>
          <Button
            variant="quiet"
            icon="chevronLeft"
            iconLabel="Previous month"
            onPress={() => {
              go(addMonths(month, -1));
            }}
          />
          <span className={styles.month} aria-live="polite">
            {formatMonth(month)}
          </span>
          <Button
            variant="quiet"
            icon="chevronRight"
            iconLabel="Next month"
            isDisabled={month >= thisMonth}
            onPress={() => {
              go(addMonths(month, 1));
            }}
          />
        </div>
        <Button
          variant="secondary"
          icon="download"
          isDisabled={busy || !main}
          onPress={() => void download()}
        >
          {busy ? 'Preparing the file' : 'Download CSV'}
        </Button>
      </div>
      {problem && (
        <Banner tone="problem" icon="alert">
          {problem}
        </Banner>
      )}
      {body}
    </div>
  );
}
