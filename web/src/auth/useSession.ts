import { createContext, use } from 'react';
import type { SessionKind } from './tokens';

export type SessionStatus = 'signed-in' | 'signed-out';

export interface SessionValue {
  status: SessionStatus;
  kind: SessionKind | null;
  /** Why the last session ended, shown once on the start page. */
  endedBecause: string | null;
  startGuest: () => Promise<void>;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  endSession: (reason: string | null) => void;
}

export const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = use(SessionContext);
  if (!value) throw new Error('useSession must be used inside SessionProvider');
  return value;
}
