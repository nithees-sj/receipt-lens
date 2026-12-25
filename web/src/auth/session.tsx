import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, connectSession } from '../api/client';
import type { GuestSession } from '../api/types';
import { config } from '../app/config';
import * as cognito from './cognito';
import { SessionContext, type SessionValue } from './useSession';
import { accessToken, forgetSession, keepSession, storedSession, type SessionKind } from './tokens';

const EXPIRED = 'Your session has ended. Sign in again, or start a new guest session.';

/**
 * The API client gets its token source when this module loads, not in an
 * effect: React runs a child's effects before its parent's, so the first
 * queries would otherwise go out without a token after a page reload.
 */
let whenUnauthorised: () => void = () => undefined;
connectSession(accessToken, () => {
  whenUnauthorised();
});

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<SessionKind | null>(() => storedSession()?.kind ?? null);
  const [endedBecause, setEndedBecause] = useState<string | null>(null);

  const endSession = useCallback(
    (reason: string | null) => {
      forgetSession();
      queryClient.clear();
      setKind(null);
      setEndedBecause(reason);
    },
    [queryClient],
  );

  useEffect(() => {
    whenUnauthorised = () => {
      endSession(EXPIRED);
    };
  }, [endSession]);

  const begin = useCallback(
    (next: SessionKind) => {
      queryClient.clear();
      setEndedBecause(null);
      setKind(next);
    },
    [queryClient],
  );

  const startGuest = useCallback(async () => {
    const session = await api<GuestSession>('/guest', { method: 'POST' });
    keepSession('guest', session.clientId, {
      accessToken: session.accessToken,
      refreshToken: session.refreshToken,
      expiresIn: session.expiresIn,
    });
    begin('guest');
  }, [begin]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      const tokens = await cognito.signIn(email, password);
      keepSession('member', config.memberClientId, tokens);
      begin('member');
    },
    [begin],
  );

  const signOut = useCallback(async () => {
    const stored = storedSession();
    // The local session ends first, so a tab closed or a network lost during sign-out
    // still leaves nobody signed in here. Revoking the refresh token is best effort.
    endSession(null);
    if (stored) {
      await cognito.revoke(stored.clientId, stored.refreshToken).catch(() => undefined);
    }
  }, [endSession]);

  const value = useMemo<SessionValue>(
    () => ({
      status: kind ? 'signed-in' : 'signed-out',
      kind,
      endedBecause,
      startGuest,
      signIn,
      signOut,
      endSession,
    }),
    [kind, endedBecause, startGuest, signIn, signOut, endSession],
  );

  return <SessionContext value={value}>{children}</SessionContext>;
}
