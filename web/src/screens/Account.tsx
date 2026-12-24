import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate } from 'react-router';
import { api, ApiProblem } from '../api/client';
import { useMe } from '../api/queries';
import { useSession } from '../auth/useSession';
import { Button } from '../components/Button';
import { Dialog, DialogActions } from '../components/Dialog';
import { ErrorState, Skeleton } from '../components/Feedback';
import { TextField } from '../components/Field';
import { formatMoment } from '../lib/dates';
import styles from './Info.module.css';
import page from './Page.module.css';

const CONFIRM_WORD = 'DELETE';

export function Account() {
  const me = useMe();
  const { signOut, endSession } = useSession();
  const navigate = useNavigate();
  const [asking, setAsking] = useState(false);
  const [typed, setTyped] = useState('');

  const remove = useMutation({
    mutationFn: () => api('/account', { method: 'DELETE' }),
    onSuccess: () => {
      endSession('Your account and all its bills and photos were deleted.');
      void navigate('/');
    },
  });

  if (me.isPending) {
    return (
      <div className={`${page.page} ${page.narrow}`} role="status">
        <span className="visually-hidden">Loading your account</span>
        <Skeleton width="40%" height="2rem" />
        <Skeleton height="8rem" />
      </div>
    );
  }
  if (me.isError) {
    return (
      <div className={`${page.page} ${page.narrow}`}>
        <ErrorState
          title="We could not load your account"
          message={me.error.message}
          onRetry={() => void me.refetch()}
        />
      </div>
    );
  }

  const { data } = me;
  const left = Math.max(0, data.reads.limit - data.reads.used);

  return (
    <div className={`${page.page} ${page.narrow}`}>
      <h1>Account</h1>
      <section className={page.sheet} aria-labelledby="who">
        <h2 id="who">{data.isGuest ? 'Guest session' : 'Your account'}</h2>
        <dl className={styles.facts}>
          <dt>{data.isGuest ? 'Session' : 'Email'}</dt>
          <dd>{data.isGuest ? 'Guest, no sign-up' : data.email}</dd>
          <dt>{data.isGuest ? 'Reads left' : 'Reads left today'}</dt>
          <dd>
            {left} of {data.reads.limit}
            {data.reads.resetsAt && !data.isGuest
              ? `, more from ${formatMoment(data.reads.resetsAt)}`
              : ''}
          </dd>
          {data.guestExpiresAt && (
            <>
              <dt>Deleted at</dt>
              <dd>{formatMoment(data.guestExpiresAt)}, with all its bills and photos</dd>
            </>
          )}
        </dl>
        <div className={page.actions}>
          <Button
            variant="secondary"
            icon="person"
            onPress={() => void signOut().then(() => navigate('/'))}
          >
            Sign out
          </Button>
        </div>
      </section>
      <section className={`${page.sheet} ${styles.danger}`} aria-labelledby="delete">
        <h2 id="delete">Delete my account</h2>
        <p>
          This deletes every bill, every photo and your sign-in straight away. You cannot undo it.
        </p>
        <div className={page.actions}>
          <Button
            variant="danger"
            icon="trash"
            onPress={() => {
              setAsking(true);
            }}
          >
            Delete my account
          </Button>
        </div>
      </section>
      <Dialog
        title="Delete your account?"
        isOpen={asking}
        onOpenChange={setAsking}
        role="alertdialog"
      >
        <p>Every bill, photo and your sign-in will be deleted. Type {CONFIRM_WORD} to confirm.</p>
        <TextField
          label={`Type ${CONFIRM_WORD}`}
          value={typed}
          onChange={setTyped}
          autoComplete="off"
        />
        {remove.isError && (
          <p role="alert">
            {remove.error instanceof ApiProblem
              ? remove.error.message
              : 'We could not delete your account. Try again.'}
          </p>
        )}
        <DialogActions>
          <Button
            variant="secondary"
            onPress={() => {
              setAsking(false);
              setTyped('');
            }}
          >
            Keep my account
          </Button>
          <Button
            variant="danger"
            isDisabled={typed !== CONFIRM_WORD || remove.isPending}
            onPress={() => {
              remove.mutate();
            }}
          >
            {remove.isPending ? 'Deleting everything' : 'Delete my account'}
          </Button>
        </DialogActions>
      </Dialog>
    </div>
  );
}
