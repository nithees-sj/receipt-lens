import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as cognito from './cognito';
import { SessionProvider } from './session';
import { storedSession } from './tokens';
import { useSession } from './useSession';

function Status() {
  const { status, signOut } = useSession();
  return (
    <button type="button" onClick={() => void signOut()}>
      {status}
    </button>
  );
}

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('signing out', () => {
  it('ends the session at once, even while the sign-in service has not answered', async () => {
    localStorage.setItem(
      'receipt-lens.session',
      JSON.stringify({ kind: 'member', clientId: 'member-client', refreshToken: 'refresh' }),
    );
    // Cognito never answers, as when the tab closes or the network drops during sign-out.
    const revoke = vi.spyOn(cognito, 'revoke').mockReturnValue(new Promise(() => undefined));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <SessionProvider>
          <Status />
        </SessionProvider>
      </QueryClientProvider>,
    );
    expect(screen.getByRole('button').textContent).toBe('signed-in');

    await act(async () => {
      screen.getByRole('button').click();
      await Promise.resolve();
    });

    expect(storedSession()).toBeNull();
    expect(screen.getByRole('button').textContent).toBe('signed-out');
    // The refresh token is still revoked, best effort, with the values it had.
    expect(revoke).toHaveBeenCalledWith('member-client', 'refresh');
  });
});
