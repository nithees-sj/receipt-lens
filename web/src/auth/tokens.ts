import { refresh, SignInProblem, type Tokens } from './cognito';

/**
 * The access token lives only in memory. The refresh token is kept in local
 * storage so a closed tab can carry on while bills are being read; a strict
 * Content-Security-Policy and no third-party scripts limit who could read it.
 */

export type SessionKind = 'guest' | 'member';

interface Stored {
  kind: SessionKind;
  clientId: string;
  refreshToken: string;
}

const STORAGE_KEY = 'receipt-lens.session';
const EARLY_REFRESH_MS = 60_000;

let access: { token: string; expiresAt: number } | null = null;
let inFlight: Promise<string | null> | null = null;

function isStored(value: unknown): value is Stored {
  if (typeof value !== 'object' || value === null) return false;
  const record = value as Record<string, unknown>;
  return (
    (record.kind === 'guest' || record.kind === 'member') &&
    typeof record.clientId === 'string' &&
    typeof record.refreshToken === 'string'
  );
}

export function storedSession(): Stored | null {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? 'null');
    return isStored(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function keepSession(kind: SessionKind, clientId: string, tokens: Tokens): void {
  if (!tokens.refreshToken) throw new Error('Sign-in did not return a refresh token');
  const stored: Stored = { kind, clientId, refreshToken: tokens.refreshToken };
  localStorage.setItem(STORAGE_KEY, JSON.stringify(stored));
  access = { token: tokens.accessToken, expiresAt: Date.now() + tokens.expiresIn * 1000 };
}

export function forgetSession(): void {
  localStorage.removeItem(STORAGE_KEY);
  access = null;
  inFlight = null;
}

/** Return a valid access token, refreshing it first if it is about to expire. */
export async function accessToken(): Promise<string | null> {
  if (access && access.expiresAt - Date.now() > EARLY_REFRESH_MS) return access.token;
  const stored = storedSession();
  if (!stored) return null;
  inFlight ??= refresh(stored.clientId, stored.refreshToken)
    .then((tokens) => {
      access = { token: tokens.accessToken, expiresAt: Date.now() + tokens.expiresIn * 1000 };
      return tokens.accessToken;
    })
    .catch((error: unknown) => {
      if (error instanceof SignInProblem && error.code === 'NotAuthorizedException') {
        forgetSession();
      }
      return null;
    })
    .finally(() => {
      inFlight = null;
    });
  return inFlight;
}
