import { useState } from 'react';
import { useNavigate } from 'react-router';
import { ApiProblem } from '../api/client';
import { useSession } from '../auth/useSession';
import { Button, ButtonLink } from '../components/Button';
import { CleanCopy } from '../components/CleanCopy';
import { Banner } from '../components/Feedback';
import { sampleBill, sampleById } from '../fixtures/sampleBill';
import page from './Page.module.css';
import styles from './Start.module.css';

const SHOWN = sampleById('guest-02');
const SHOWN_BILL = sampleBill(SHOWN, 'start-sample', '2026-12-20T09:00:00Z');
const SHOWN_SMALL = `/${SHOWN.photo.replace(/\.jpg$/, '-480.jpg')}`;

export function Start() {
  const { status, startGuest, endedBecause } = useSession();
  const [starting, setStarting] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const navigate = useNavigate();

  const tryIt = async (): Promise<void> => {
    setStarting(true);
    setProblem(null);
    try {
      await startGuest();
      void navigate('/bills');
    } catch (error) {
      setProblem(
        error instanceof ApiProblem
          ? error.message
          : 'We could not start a guest session. Try again.',
      );
      setStarting(false);
    }
  };

  return (
    <div className={page.page}>
      {endedBecause && <Banner>{endedBecause}</Banner>}
      <section className={styles.hero} aria-labelledby="start-heading">
        <div className={styles.text}>
          <h1 id="start-heading">Photograph a bill. See where the money went.</h1>
          <p className={page.lead}>
            Receipt Lens reads the shop, date, items, tax and total from a photo of a bill, checks
            that the numbers add up, and shows your spending month by month.
          </p>
          {problem && (
            <Banner tone="problem" icon="alert">
              {problem}
            </Banner>
          )}
          <div className={page.actions}>
            {status === 'signed-in' ? (
              <ButtonLink href="/bills" variant="primary">
                Go to your bills
              </ButtonLink>
            ) : (
              <>
                <Button
                  variant="primary"
                  isDisabled={starting}
                  onPress={() => {
                    void tryIt();
                  }}
                >
                  {starting ? 'Starting your guest session' : 'Try it now'}
                </Button>
                <ButtonLink href="/sign-in" variant="secondary">
                  Sign in
                </ButtonLink>
              </>
            )}
          </div>
          <p className={page.muted}>
            No sign-up needed. A guest session comes with 8 sample bills and 3 reads of your own
            photos, and is deleted after 24 hours.
          </p>
        </div>
        <div className={styles.exhibit}>
          <figure className={styles.photo}>
            <img
              src={SHOWN_SMALL}
              alt={`A paper bill from ${SHOWN.shopName}, lying on a table`}
              width={480}
              height={640}
              fetchPriority="high"
            />
            <figcaption className={styles.caption}>The photo</figcaption>
          </figure>
          <figure>
            <CleanCopy bill={SHOWN_BILL} />
            <figcaption className={styles.caption}>The clean copy, read and checked</figcaption>
          </figure>
        </div>
      </section>
      <ol className={styles.how} aria-label="How it works">
        <li>
          <h2>1. Add photos</h2>
          <p className={page.muted}>
            Drop in photos, pick them from your phone, or take one with the camera. Each photo is
            shrunk in your browser before it is sent.
          </p>
        </li>
        <li>
          <h2>2. It reads them</h2>
          <p className={page.muted}>
            An AI model copies what is printed. It never guesses: anything it cannot read is left
            for you to fill in.
          </p>
        </li>
        <li>
          <h2>3. The sums are checked</h2>
          <p className={page.muted}>
            Items, plus tax and charges, minus discounts, plus or minus round-off, must match the
            total within ₹1. If not, the bill turns pink and shows the difference.
          </p>
        </li>
      </ol>
    </div>
  );
}
