import { setupWorker } from 'msw/browser';
import { handlers } from './handlers';
import { createStore, SCENARIOS, type Scenario } from './store';

const SCENARIO_KEY = 'receipt-lens.mock-scenario';
const SESSION_KEY = 'receipt-lens.session';

function isScenario(value: string | null): value is Scenario {
  return value !== null && (SCENARIOS as readonly string[]).includes(value);
}

/**
 * Start Mock Service Worker. `?scenario=` picks the data (kept for the rest of
 * the tab's life), and `?session=guest` or `?session=member` starts signed in,
 * so a screenshot script can open any screen directly.
 */
export async function startMocks(): Promise<void> {
  const params = new URLSearchParams(location.search);
  const asked = params.get('scenario');
  if (isScenario(asked)) sessionStorage.setItem(SCENARIO_KEY, asked);
  const kept = sessionStorage.getItem(SCENARIO_KEY);
  const scenario: Scenario = isScenario(kept) ? kept : 'guest';

  const session = params.get('session');
  if (session === 'guest' || session === 'member') {
    localStorage.setItem(
      SESSION_KEY,
      JSON.stringify({
        kind: session,
        clientId: session === 'guest' ? 'mock-guest-client' : 'mock-member-client',
        refreshToken: `mock-refresh-${session}`,
      }),
    );
  }

  const worker = setupWorker(...handlers(createStore(scenario)));
  await worker.start({ onUnhandledFrame: 'bypass', quiet: true });
}
