import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useOutletContext, useParams } from 'react-router';
import { api, ApiProblem } from '../api/client';
import { keys, useBill } from '../api/queries';
import type { Bill } from '../api/types';
import { Button, ButtonLink } from '../components/Button';
import { CleanCopy } from '../components/CleanCopy';
import { Dialog, DialogActions } from '../components/Dialog';
import { Banner, ErrorState, Skeleton } from '../components/Feedback';
import { PhotoViewer } from '../components/PhotoViewer';
import { StateLabel } from '../components/StateLabel';
import { formatMoment, formatShortDate } from '../lib/dates';
import { billName, REASONS, STATES } from '../lib/states';
import { BillEditor } from './BillEditor';
import type { BillsOutlet } from './Bills';
import styles from './BillDetail.module.css';

const PRINTED_KEY = 'receipt-lens.printed';
const TAX_WORDS = {
  added: 'Tax was added on top of the items.',
  included: 'Tax was already inside the item prices.',
  none: 'This bill has no tax lines.',
} as const;

function seenBills(): Set<string> {
  try {
    return new Set<string>(JSON.parse(localStorage.getItem(PRINTED_KEY) ?? '[]') as string[]);
  } catch {
    return new Set();
  }
}

/**
 * The lines print in only the first time a person sees a freshly read bill.
 * The choice is made once per bill while rendering, then remembered.
 */
function useFirstPrint(bill: Bill | undefined): boolean {
  const ready = bill?.reading && STATES[bill.state].finished && bill.state !== 'failed';
  const billId = ready ? bill.billId : null;
  const [decided, setDecided] = useState<{ billId: string; printing: boolean } | null>(null);
  if (billId && decided?.billId !== billId) {
    setDecided({ billId, printing: !seenBills().has(billId) });
  }
  useEffect(() => {
    if (!decided?.printing) return;
    const seen = seenBills();
    seen.add(decided.billId);
    localStorage.setItem(PRINTED_KEY, JSON.stringify([...seen].slice(-200)));
  }, [decided]);
  return decided?.billId === billId && decided.printing;
}

/** Left and right arrows step through the list, unless the person is typing or scrolling the photo. */
function useArrowKeys(previous: string | null, next: string | null): void {
  const navigate = useNavigate();
  useEffect(() => {
    const onKey = (event: KeyboardEvent): void => {
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
      const target = event.target as HTMLElement;
      if (
        target.closest(
          'input, textarea, select, [contenteditable], [role="dialog"], [data-keep-arrows]',
        )
      )
        return;
      const to = event.key === 'ArrowLeft' ? previous : event.key === 'ArrowRight' ? next : null;
      if (!to) return;
      event.preventDefault();
      void navigate(`/bills/${to}`);
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
    };
  }, [previous, next, navigate]);
}

function ReadingFacts({ bill }: { bill: Bill }) {
  if (!bill.reading) return null;
  const { reading } = bill;
  return (
    <details className={styles.how}>
      <summary>How this bill was read</summary>
      <dl className={styles.facts}>
        <dt>Model</dt>
        <dd>{reading.modelId}</dd>
        <dt>Prompt version</dt>
        <dd>{reading.promptVersion}</dd>
        <dt>Tokens</dt>
        <dd>
          {reading.inputTokens.toLocaleString('en-IN')} in,{' '}
          {reading.outputTokens.toLocaleString('en-IN')} out
        </dd>
        <dt>Reading time</dt>
        <dd>{(reading.latencyMs / 1000).toFixed(1)} seconds</dd>
        <dt>Attempts</dt>
        <dd>{reading.attempts}</dd>
        <dt>Read at</dt>
        <dd>{formatMoment(reading.readAt)}</dd>
      </dl>
    </details>
  );
}

/** A fresh view for each bill, so edit mode and notices never carry over to the next one. */
export function BillDetail() {
  const { billId = '' } = useParams();
  return <BillView key={billId} billId={billId} />;
}

function BillView({ billId }: { billId: string }) {
  const { orderedIds } = useOutletContext<BillsOutlet>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: bill, isPending, isError, error, refetch } = useBill(billId);
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const printing = useFirstPrint(bill);

  const position = orderedIds.indexOf(billId);
  const previous = position > 0 ? (orderedIds[position - 1] ?? null) : null;
  const next =
    position >= 0 && position < orderedIds.length - 1 ? (orderedIds[position + 1] ?? null) : null;
  useArrowKeys(editing ? null : previous, editing ? null : next);

  const refresh = (): void => {
    void queryClient.invalidateQueries({ queryKey: keys.bill(billId) });
    void queryClient.invalidateQueries({ queryKey: keys.billLists });
    void queryClient.invalidateQueries({ queryKey: ['spending'] });
  };

  const act = useMutation({
    mutationFn: (action: 'accept' | 'retry') =>
      api<Bill>(`/bills/${billId}/${action}`, {
        method: 'POST',
        headers: bill ? { 'If-Match': String(bill.version) } : {},
      }),
    onSuccess: (_, action) => {
      setNotice(action === 'accept' ? 'Bill accepted as it is.' : 'Reading the bill again.');
      refresh();
    },
    onError: (failure) => {
      setNotice(failure instanceof ApiProblem ? failure.message : 'That did not work. Try again.');
    },
  });

  const remove = useMutation({
    mutationFn: () => api(`/bills/${billId}`, { method: 'DELETE' }),
    onSuccess: () => {
      setConfirmDelete(false);
      queryClient.removeQueries({ queryKey: keys.bill(billId) });
      refresh();
      void navigate(next ? `/bills/${next}` : previous ? `/bills/${previous}` : '/bills');
    },
  });

  const reasons = useMemo(() => bill?.reasons.filter((r) => r !== 'possible_repeat') ?? [], [bill]);

  if (isPending) {
    return (
      <div className={styles.detail} role="status">
        <span className="visually-hidden">Loading the bill</span>
        <Skeleton width="50%" height="1.75rem" />
        <Skeleton width="30%" />
        <Skeleton height="20rem" />
      </div>
    );
  }
  if (isError) {
    const gone = error instanceof ApiProblem && error.status === 404;
    return (
      <div className={styles.detail}>
        <ErrorState
          level={1}
          title={gone ? 'This bill is not here' : 'We could not load this bill'}
          message={
            gone ? 'It may have been deleted. Choose another bill from the list.' : error.message
          }
          {...(gone ? {} : { onRetry: () => void refetch() })}
        />
      </div>
    );
  }

  const name = billName(bill);
  const finished = STATES[bill.state].finished;
  const canAccept = bill.state === 'needs_check' && bill.reasons.includes('total_mismatch');
  const canRetry = bill.state === 'failed' && bill.retriesLeft > 0;
  // Failed and not-a-bill photos have no clean copy, so the photo gets the full width.
  const hasCopy = editing || !finished || (bill.state !== 'failed' && bill.state !== 'not_bill');

  return (
    <article className={styles.detail} aria-labelledby="bill-heading">
      <div className={styles.top}>
        <span className={styles.back}>
          <ButtonLink href="/bills" variant="quiet" icon="chevronLeft">
            All bills
          </ButtonLink>
        </span>
        {position >= 0 && (
          <span className={styles.position}>
            Bill {position + 1} of {orderedIds.length}
          </span>
        )}
        <span className={styles.step}>
          <ButtonLink
            variant="quiet"
            icon="chevronLeft"
            isDisabled={!previous}
            href={previous ? `/bills/${previous}` : '/bills'}
          >
            <span className="visually-hidden">Previous bill</span>
          </ButtonLink>
          <ButtonLink
            variant="quiet"
            icon="chevronRight"
            isDisabled={!next}
            href={next ? `/bills/${next}` : '/bills'}
          >
            <span className="visually-hidden">Next bill</span>
          </ButtonLink>
        </span>
      </div>
      <header className={styles.head}>
        <h1 id="bill-heading">{name}</h1>
        <p className={styles.meta}>
          <span>{bill.billDate ? formatShortDate(bill.billDate) : 'No date'}</span>
          {bill.category && <span>{bill.category}</span>}
          <StateLabel state={bill.state} />
        </p>
      </header>

      {notice && <Banner>{notice}</Banner>}

      {bill.state === 'needs_check' && (
        <Banner icon="alert" tone="problem" live={false}>
          <strong>Check this bill.</strong>
          {reasons.length > 0 && (
            <ul className={styles.reasons}>
              {reasons.map((reason) => (
                <li key={reason}>{REASONS[reason]}</li>
              ))}
            </ul>
          )}
          {bill.repeatOf && (
            <>
              {' '}
              This looks like a repeat of the bill from {bill.repeatOf.shopName ?? 'the same shop'}
              {bill.repeatOf.billDate ? ` on ${formatShortDate(bill.repeatOf.billDate)}` : ''}.{' '}
              <ButtonLink variant="quiet" href={`/bills/${bill.repeatOf.billId}`}>
                Open that bill
              </ButtonLink>
            </>
          )}
        </Banner>
      )}
      {bill.state === 'failed' && (
        <Banner icon="cross" tone="problem" live={false}>
          {bill.failure?.message ?? 'We could not read this bill.'}{' '}
          {canRetry ? 'You can try again.' : 'Type the details in yourself, or delete it.'}
        </Banner>
      )}
      {bill.state === 'not_bill' && (
        <Banner icon="notBill" live={false}>
          This photo does not look like a bill. Delete it, or type in the details if it is a bill.
        </Banner>
      )}

      <div className={styles.toolbar}>
        {finished && !editing && (
          <Button
            variant="secondary"
            icon="edit"
            onPress={() => {
              setEditing(true);
            }}
          >
            Correct details
          </Button>
        )}
        {canAccept && !editing && (
          <Button
            variant="secondary"
            icon="check"
            isDisabled={act.isPending}
            onPress={() => {
              act.mutate('accept');
            }}
          >
            Accept as it is
          </Button>
        )}
        {bill.repeatOf && !editing && (
          <Button
            variant="secondary"
            icon="check"
            isDisabled={act.isPending}
            onPress={() => {
              act.mutate('accept');
            }}
          >
            Keep both
          </Button>
        )}
        {canRetry && (
          <Button
            variant="primary"
            icon="retry"
            isDisabled={act.isPending}
            onPress={() => {
              act.mutate('retry');
            }}
          >
            Try again
          </Button>
        )}
        {finished && !editing && (
          <Button
            variant="quiet"
            icon="trash"
            onPress={() => {
              setConfirmDelete(true);
            }}
          >
            {bill.repeatOf ? 'Delete this one' : 'Delete'}
          </Button>
        )}
      </div>

      <div className={styles.body} data-copy={hasCopy ? 'true' : 'false'}>
        <div>
          {editing ? (
            <BillEditor
              bill={bill}
              onDone={(message) => {
                setEditing(false);
                setNotice(message);
                refresh();
              }}
              onCancel={() => {
                setEditing(false);
              }}
            />
          ) : finished && bill.state !== 'failed' && bill.state !== 'not_bill' ? (
            <>
              <CleanCopy bill={bill} printing={printing} />
              {bill.check?.taxMode && (
                <p className={styles.explain}>{TAX_WORDS[bill.check.taxMode]}</p>
              )}
            </>
          ) : finished ? null : (
            <div className={styles.waiting} aria-live="polite">
              <StateLabel state={bill.state} />
              <p>
                {bill.state === 'reading'
                  ? 'Reading the bill. This usually takes a few seconds.'
                  : bill.state === 'waiting'
                    ? 'The photo is in the queue and will be read next.'
                    : 'The photo is still being sent.'}
              </p>
              <Skeleton width="80%" />
              <Skeleton width="65%" />
              <Skeleton width="72%" />
            </div>
          )}
          <ReadingFacts bill={bill} />
        </div>
        <div data-keep-arrows className={styles.photo}>
          <PhotoViewer
            src={bill.photoUrl}
            alt={`The bill from ${name}, as photographed`}
            onExpired={() => void refetch()}
          />
        </div>
      </div>

      <Dialog
        title="Delete this bill?"
        isOpen={confirmDelete}
        onOpenChange={setConfirmDelete}
        role="alertdialog"
      >
        <p>This deletes the bill from {name} and its photo. You cannot undo this.</p>
        {remove.isError && <p role="alert">We could not delete the bill. Try again.</p>}
        <DialogActions>
          <Button
            variant="secondary"
            onPress={() => {
              setConfirmDelete(false);
            }}
          >
            Keep the bill
          </Button>
          <Button
            variant="danger"
            isDisabled={remove.isPending}
            onPress={() => {
              remove.mutate();
            }}
          >
            {remove.isPending ? 'Deleting' : 'Delete the bill'}
          </Button>
        </DialogActions>
      </Dialog>
    </article>
  );
}
