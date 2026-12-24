import { useMemo, useState } from 'react';
import { DropZone, isFileDropItem, type DropItem } from 'react-aria-components';
import { Outlet, useParams, useSearchParams } from 'react-router';
import { useBills, usePollUnfinished, type BillFilters } from '../api/queries';
import { CATEGORIES, type BillState, type BillSummary, type Category } from '../api/types';
import { DayGroup } from '../components/BillRow';
import { Button, ButtonLink } from '../components/Button';
import { EmptyState, ErrorState, Skeleton } from '../components/Feedback';
import { SearchField, SelectField, type Choice } from '../components/Field';
import { Icon } from '../components/Icon';
import { AddBillsMenu } from '../components/UploadMenu';
import { useUploads, type Upload } from '../hooks/useUploads';
import { addMonths, formatMonth, todayInIndia } from '../lib/dates';
import { isUnfinished, STATE_ORDER, STATES } from '../lib/states';
import styles from './Bills.module.css';

export interface BillsOutlet {
  orderedIds: readonly string[];
}

const STATE_CHOICES: Choice<BillState>[] = STATE_ORDER.map((state) => ({
  id: state,
  label: STATES[state].label,
}));
const CATEGORY_CHOICES: Choice<Category>[] = CATEGORIES.map((c) => ({ id: c, label: c }));

function monthChoices(): Choice<string>[] {
  const now = todayInIndia().slice(0, 7);
  return Array.from({ length: 12 }, (_, index) => {
    const month = addMonths(now, -index);
    return { id: month, label: formatMonth(month) };
  });
}

function useFilters(): [
  BillFilters,
  (change: Partial<Record<keyof BillFilters, string | null>>) => void,
] {
  const [params, setParams] = useSearchParams();
  const filters: BillFilters = {};
  const month = params.get('month');
  const category = params.get('category');
  const state = params.get('state');
  const q = params.get('q');
  if (month) filters.month = month;
  if (category && (CATEGORIES as readonly string[]).includes(category))
    filters.category = category as Category;
  if (state && state in STATES) filters.state = state as BillState;
  if (q) filters.q = q;
  const change = (next: Partial<Record<keyof BillFilters, string | null>>): void => {
    setParams(
      (current) => {
        const updated = new URLSearchParams(current);
        for (const [key, value] of Object.entries(next)) {
          if (value) updated.set(key, value);
          else updated.delete(key);
        }
        return updated;
      },
      { replace: true },
    );
  };
  return [filters, change];
}

function groupByDay(bills: readonly BillSummary[]): [string, BillSummary[]][] {
  const groups = new Map<string, BillSummary[]>();
  for (const bill of bills) {
    const list = groups.get(bill.effectiveDate) ?? [];
    list.push(bill);
    groups.set(bill.effectiveDate, list);
  }
  return [...groups.entries()];
}

function UploadLine({ upload }: { upload: Upload }) {
  const { retry, dismiss } = useUploads();
  const words: Record<Upload['status'], string> = {
    queued: 'Waiting to start',
    preparing: 'Shrinking the photo',
    uploading: `Uploading ${String(upload.percent)}%`,
    paused: 'Paused',
    failed: 'Not added',
    done: 'Added',
  };
  return (
    <li className={styles.upload} data-status={upload.status}>
      <span>
        <span className={styles.uploadName}>{upload.name}</span>
        <br />
        <span role={upload.status === 'failed' ? 'alert' : undefined}>
          {upload.message ?? words[upload.status]}
        </span>
      </span>
      <span className={styles.uploadActions}>
        {upload.existingBillId && (
          <ButtonLink variant="quiet" href={`/bills/${upload.existingBillId}`}>
            Open that bill
          </ButtonLink>
        )}
        {upload.status === 'failed' && upload.retryable && (
          <Button
            variant="quiet"
            onPress={() => {
              retry(upload.localId);
            }}
          >
            Try again
          </Button>
        )}
        {(upload.status === 'failed' || upload.status === 'paused') && (
          <Button
            variant="quiet"
            onPress={() => {
              dismiss(upload.localId);
            }}
          >
            Remove
          </Button>
        )}
      </span>
    </li>
  );
}

function SkeletonRows() {
  return (
    <div role="status">
      <span className="visually-hidden">Loading your bills</span>
      {[70, 55, 80, 60].map((width) => (
        <div key={width} className={styles.skeletonRow}>
          <Skeleton width={`${String(width)}%`} />
          <Skeleton width="35%" height="0.75em" />
        </div>
      ))}
    </div>
  );
}

export function Bills() {
  const { billId } = useParams();
  const [filters, setFilter] = useFilters();
  const { uploads, addPhotos, percentFor } = useUploads();
  const bills = useBills(filters);
  const months = useMemo(() => monthChoices(), []);

  const all = useMemo(() => bills.data?.pages.flatMap((page) => page.bills) ?? [], [bills.data]);
  const groups = useMemo(() => groupByDay(all), [all]);
  const unfinished = all.filter((bill) => isUnfinished(bill.state)).map((bill) => bill.billId);
  const pending = uploads.filter((u) => u.billId).map((u) => u.billId ?? '');
  usePollUnfinished([...unfinished, ...pending]);

  const visibleUploads = uploads.filter(
    (u) => u.status !== 'done' && (u.status !== 'uploading' || !u.billId),
  );
  const filtered = Object.keys(filters).length > 0;
  const activeFilters = [filters.month, filters.category, filters.state].filter(Boolean).length;
  const [filtersOpen, setFiltersOpen] = useState(activeFilters > 0);
  const outlet: BillsOutlet = { orderedIds: all.map((bill) => bill.billId) };

  const onDrop = async (items: DropItem[]): Promise<void> => {
    const files = await Promise.all(
      items
        .filter(isFileDropItem)
        .filter((item) => item.type.startsWith('image/'))
        .map((item) => item.getFile()),
    );
    if (files.length > 0) addPhotos(files, 'upload');
  };

  let body;
  if (bills.isPending) {
    body = <SkeletonRows />;
  } else if (bills.isError) {
    body = (
      <ErrorState
        title="We could not load your bills"
        message={bills.error.message}
        onRetry={() => void bills.refetch()}
      />
    );
  } else if (all.length === 0 && filtered) {
    body = (
      <EmptyState
        title="No bills match these filters"
        action={
          <Button
            variant="secondary"
            onPress={() => {
              setFilter({ month: null, category: null, state: null, q: null });
            }}
          >
            Clear filters
          </Button>
        }
      >
        Try another month, category or state, or search for a different shop.
      </EmptyState>
    );
  } else if (all.length === 0) {
    body = (
      <EmptyState title="No bills yet" action={<AddBillsMenu />}>
        Add a photo of a shop bill. You can also drop photos anywhere on this list.
      </EmptyState>
    );
  } else {
    body = (
      <>
        {groups.map(([date, dayBills]) => (
          <DayGroup
            key={date}
            date={date}
            bills={dayBills}
            selectedId={billId ?? null}
            percentFor={percentFor}
          />
        ))}
        {bills.hasNextPage && (
          <div className={styles.more}>
            <Button
              variant="secondary"
              full
              isDisabled={bills.isFetchingNextPage}
              onPress={() => void bills.fetchNextPage()}
            >
              {bills.isFetchingNextPage ? 'Loading more bills' : 'Show more bills'}
            </Button>
          </div>
        )}
      </>
    );
  }

  return (
    <div className={styles.layout} data-open={billId ? 'true' : 'false'}>
      <section className={styles.list} aria-labelledby="bills-heading">
        <div className={styles.listHead}>
          <div className={styles.titleRow}>
            <h1 id="bills-heading">Bills</h1>
            <span className={styles.addDesktop}>
              <AddBillsMenu />
            </span>
          </div>
          <div className={styles.searchRow}>
            <SearchField
              label="Search by shop"
              placeholder="Search by shop"
              value={filters.q ?? ''}
              onChange={(q) => {
                setFilter({ q });
              }}
            />
            <Button
              variant="secondary"
              icon="filter"
              aria-expanded={filtersOpen}
              aria-controls="bill-filters"
              onPress={() => {
                setFiltersOpen((open) => !open);
              }}
            >
              {activeFilters > 0 ? `Filters · ${String(activeFilters)}` : 'Filters'}
            </Button>
          </div>
          {filtersOpen && (
            <div id="bill-filters" className={styles.filters}>
              <SelectField
                label="Month"
                allLabel="All months"
                choices={months}
                value={filters.month ?? null}
                onChange={(month) => {
                  setFilter({ month });
                }}
              />
              <SelectField
                label="Category"
                allLabel="All categories"
                choices={CATEGORY_CHOICES}
                value={filters.category ?? null}
                onChange={(category) => {
                  setFilter({ category });
                }}
              />
              <SelectField
                label="State"
                allLabel="All states"
                choices={STATE_CHOICES}
                value={filters.state ?? null}
                onChange={(state) => {
                  setFilter({ state });
                }}
              />
              {activeFilters > 0 && (
                <Button
                  variant="quiet"
                  onPress={() => {
                    setFilter({ month: null, category: null, state: null });
                  }}
                >
                  Clear filters
                </Button>
              )}
            </div>
          )}
        </div>
        {visibleUploads.length > 0 && (
          <div className={styles.adding} aria-live="polite">
            <h2>
              <Icon name="upload" size={16} /> Adding {visibleUploads.length}{' '}
              {visibleUploads.length === 1 ? 'photo' : 'photos'}
            </h2>
            <ul className={styles.rows}>
              {visibleUploads.map((upload) => (
                <UploadLine key={upload.localId} upload={upload} />
              ))}
            </ul>
          </div>
        )}
        <DropZone
          className={styles.drop}
          aria-label="Drop bill photos here"
          onDrop={(event) => void onDrop(event.items)}
        >
          <div className={styles.scroll}>{body}</div>
        </DropZone>
      </section>
      <div className={styles.pane}>
        {billId ? (
          <Outlet context={outlet} />
        ) : (
          <div className={styles.choose}>
            <h2>Choose a bill</h2>
            <p>Its photo and clean copy open here. Use the arrow keys to move between bills.</p>
          </div>
        )}
      </div>
    </div>
  );
}
