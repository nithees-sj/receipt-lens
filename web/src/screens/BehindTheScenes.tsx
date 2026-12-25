import type { ReactNode } from 'react';
import { useStatus } from '../api/queries';
import type { LiveTest, Status } from '../api/types';
import { ErrorState, Skeleton } from '../components/Feedback';
import { formatMoment } from '../lib/dates';
import styles from './Info.module.css';
import page from './Page.module.css';

const NOT_MEASURED = 'Not measured yet';

function Unmeasured() {
  return <span className={styles.unmeasured}>{NOT_MEASURED}</span>;
}

const LIVE_TEST = (
  <p>
    The live test uploads 100 bills at once and checks that every one is read once, with none lost.
  </p>
);

/** `test` is undefined while loading: a placeholder line, so nothing below it moves. */
function LiveTestFacts({ test }: { test: LiveTest | null | undefined }) {
  if (test === undefined) {
    return (
      <>
        {LIVE_TEST}
        <p>
          <Skeleton width="12ch" inline />
        </p>
      </>
    );
  }
  if (test === null) {
    return (
      <>
        {LIVE_TEST}
        <p>
          <Unmeasured />.
        </p>
      </>
    );
  }
  return (
    <dl className={styles.facts}>
      <dt>When</dt>
      <dd>{formatMoment(test.ranAt)}</dd>
      <dt>Result</dt>
      <dd>
        {test.passed ? 'Passed' : 'Failed'}: {test.summary}
      </dd>
      <dt>Bills finished</dt>
      <dd>
        {test.billsFinished} of {test.billsSent}, in {Math.round(test.durationSeconds)} seconds
      </dd>
      <dt>Reading accuracy</dt>
      <dd>
        {test.accuracy ? (
          `Total ${String(test.accuracy.totalPercent)}%, date ${String(test.accuracy.datePercent)}%, shop ${String(test.accuracy.shopPercent)}%`
        ) : (
          <Unmeasured />
        )}
      </dd>
      <dt>Cost of 100 reads</dt>
      <dd>
        {test.costFor100BillsUsd === null ? (
          <Unmeasured />
        ) : (
          `US$${test.costFor100BillsUsd.toFixed(2)}`
        )}
      </dd>
    </dl>
  );
}

export function BehindTheScenes() {
  const status = useStatus();
  const data = status.data;
  /** While loading, each value is a placeholder on the same line, so nothing below it moves. */
  const shown = (pick: (s: Status) => ReactNode): ReactNode =>
    data ? pick(data) : <Skeleton width="4ch" inline />;

  const numbers = status.isError ? (
    <ErrorState
      title="We could not load the numbers"
      message={status.error.message}
      onRetry={() => void status.refetch()}
    />
  ) : (
    <>
      {status.isPending && (
        <span role="status" className="visually-hidden">
          Loading the numbers
        </span>
      )}
      <dl className={styles.counts}>
        <div className={styles.count}>
          <dt>Waiting</dt>
          <dd>{shown((s) => s.waiting)}</dd>
        </div>
        <div className={styles.count}>
          <dt>Being read</dt>
          <dd>{shown((s) => s.reading)}</dd>
        </div>
        <div className={styles.count}>
          <dt>Done today</dt>
          <dd>{shown((s) => s.doneToday)}</dd>
        </div>
        <div className={styles.count}>
          <dt>Failed today</dt>
          <dd>{shown((s) => s.failedToday)}</dd>
        </div>
      </dl>
      <dl className={styles.facts}>
        <dt>Average reading time today</dt>
        <dd>
          {shown((s) =>
            s.averageReadMs === null ? (
              <Unmeasured />
            ) : (
              `${(s.averageReadMs / 1000).toFixed(1)} seconds`
            ),
          )}
        </dd>
        <dt>Messages on the queue</dt>
        <dd>{shown((s) => s.queueDepth ?? <Unmeasured />)}</dd>
        <dt>Set aside after five failed tries</dt>
        <dd>{shown((s) => s.deadLetters ?? <Unmeasured />)}</dd>
      </dl>
      <p className={styles.updated}>
        {data ? `Updated ${formatMoment(data.measuredAt)}. ` : 'Loading. '}This page refreshes every
        10 seconds. Today means today in India.
      </p>
    </>
  );

  return (
    <div className={page.page}>
      <h1>Behind the scenes</h1>
      <p className={page.lead}>
        What Receipt Lens is doing right now, measured from the live system. A number that has not
        been measured says so.
      </p>
      <section className={page.prose} aria-labelledby="right-now">
        <h2 id="right-now">Right now</h2>
        {numbers}
      </section>
      <section className={page.prose} aria-labelledby="live-test">
        <h2 id="live-test">Last live test</h2>
        <LiveTestFacts test={data ? data.lastLiveTest : status.isError ? null : undefined} />
      </section>
      <section className={page.prose} aria-labelledby="path">
        <h2 id="path">The path of one bill</h2>
        <ol className={styles.steps}>
          <li>
            Your browser shrinks the photo to 2,000 pixels on its long side and saves it as a JPEG,
            which also drops location data.
          </li>
          <li>
            The API checks your daily limit, creates the bill and hands back a short-lived upload
            form that only accepts an image up to 8 MB.
          </li>
          <li>The photo goes straight to private storage, which puts a message on a queue.</li>
          <li>
            A worker takes one bill at a time, asks the AI model to copy what is printed, and checks
            the answer. The code, not the model, does all the arithmetic.
          </li>
          <li>
            Your browser asks for updates every two seconds while a bill is being read, then stops.
          </li>
        </ol>
      </section>
    </div>
  );
}
