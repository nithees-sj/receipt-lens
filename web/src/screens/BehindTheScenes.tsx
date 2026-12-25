import { useStatus } from '../api/queries';
import type { LiveTest } from '../api/types';
import { ErrorState, Skeleton } from '../components/Feedback';
import { formatMoment } from '../lib/dates';
import styles from './Info.module.css';
import page from './Page.module.css';

const NOT_MEASURED = 'Not measured yet';

function Unmeasured() {
  return <span className={styles.unmeasured}>{NOT_MEASURED}</span>;
}

function LiveTestFacts({ test }: { test: LiveTest | null }) {
  if (!test) {
    return (
      <p>
        <Unmeasured />. The live test uploads 100 bills at once and checks that every one is read
        once, with none lost.
      </p>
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

  let numbers;
  if (status.isPending) {
    numbers = (
      <div role="status">
        <span className="visually-hidden">Loading the numbers</span>
        <Skeleton height="5rem" />
      </div>
    );
  } else if (status.isError) {
    numbers = (
      <ErrorState
        title="We could not load the numbers"
        message={status.error.message}
        onRetry={() => void status.refetch()}
      />
    );
  } else {
    const s = status.data;
    numbers = (
      <>
        <dl className={styles.counts}>
          <div className={styles.count}>
            <dt>Waiting</dt>
            <dd>{s.waiting}</dd>
          </div>
          <div className={styles.count}>
            <dt>Being read</dt>
            <dd>{s.reading}</dd>
          </div>
          <div className={styles.count}>
            <dt>Done today</dt>
            <dd>{s.doneToday}</dd>
          </div>
          <div className={styles.count}>
            <dt>Failed today</dt>
            <dd>{s.failedToday}</dd>
          </div>
        </dl>
        <dl className={styles.facts}>
          <dt>Average reading time today</dt>
          <dd>
            {s.averageReadMs === null ? (
              <Unmeasured />
            ) : (
              `${(s.averageReadMs / 1000).toFixed(1)} seconds`
            )}
          </dd>
          <dt>Messages on the queue</dt>
          <dd>{s.queueDepth ?? <Unmeasured />}</dd>
          <dt>Set aside after five failed tries</dt>
          <dd>{s.deadLetters ?? <Unmeasured />}</dd>
        </dl>
        <p className={styles.updated}>
          Updated {formatMoment(s.measuredAt)}. This page refreshes every 10 seconds. Today means
          today in India.
        </p>
      </>
    );
  }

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
        <LiveTestFacts test={status.data?.lastLiveTest ?? null} />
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
