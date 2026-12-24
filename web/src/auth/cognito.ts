import { config } from '../app/config';

/**
 * A tiny client for the parts of the Cognito user pool API the app uses. The
 * browser talks to Cognito directly, so passwords never pass through our API.
 */

export class SignInProblem extends Error {
  constructor(
    readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = 'SignInProblem';
  }
}

const MESSAGES: Readonly<Record<string, string>> = {
  NotAuthorizedException: 'That email and password do not match. Check them and try again.',
  UserNotConfirmedException: 'Confirm your email first. We sent a code to your inbox.',
  UsernameExistsException: 'There is already an account with this email. Sign in instead.',
  CodeMismatchException: 'That code is not right. Check the email we sent and try again.',
  ExpiredCodeException: 'That code has expired. Send a new code and use that one.',
  InvalidPasswordException: 'Use a password of at least 10 characters.',
  InvalidParameterException: 'Check the email address and try again.',
  LimitExceededException: 'Too many tries. Wait a few minutes, then try again.',
  TooManyRequestsException: 'Too many tries. Wait a few minutes, then try again.',
  TooManyFailedAttemptsException: 'Too many tries. Wait a few minutes, then try again.',
  CodeDeliveryFailureException: 'We could not send the email. Check the address and try again.',
};

const UNREACHABLE = 'We could not reach the sign-in service. Check your connection and try again.';

export interface Tokens {
  accessToken: string;
  refreshToken: string | null;
  expiresIn: number;
}

interface AuthenticationResult {
  AccessToken: string;
  RefreshToken?: string;
  ExpiresIn: number;
}

async function call<T>(action: string, body: Record<string, unknown>): Promise<T> {
  let response: Response;
  try {
    response = await fetch(config.cognitoEndpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/x-amz-json-1.1',
        'X-Amz-Target': `AWSCognitoIdentityProviderService.${action}`,
      },
      body: JSON.stringify(body),
    });
  } catch {
    throw new SignInProblem('network', UNREACHABLE);
  }
  const data = (await response.json().catch(() => ({}))) as Record<string, unknown>;
  if (!response.ok) {
    const raw = typeof data.__type === 'string' ? data.__type : '';
    const type = raw.split('#').pop() ?? '';
    const detail = typeof data.message === 'string' ? data.message : '';
    const tooMany = type === 'NotAuthorizedException' && /attempts exceeded/i.test(detail);
    const code = tooMany ? 'TooManyFailedAttemptsException' : type;
    throw new SignInProblem(code, MESSAGES[code] ?? 'Sign-in failed. Try again in a minute.');
  }
  return data as T;
}

function tokensFrom(result: AuthenticationResult): Tokens {
  return {
    accessToken: result.AccessToken,
    refreshToken: result.RefreshToken ?? null,
    expiresIn: result.ExpiresIn,
  };
}

export async function signIn(email: string, password: string): Promise<Tokens> {
  const data = await call<{ AuthenticationResult: AuthenticationResult }>('InitiateAuth', {
    AuthFlow: 'USER_PASSWORD_AUTH',
    ClientId: config.memberClientId,
    AuthParameters: { USERNAME: email, PASSWORD: password },
  });
  return tokensFrom(data.AuthenticationResult);
}

export async function refresh(clientId: string, refreshToken: string): Promise<Tokens> {
  const data = await call<{ AuthenticationResult: AuthenticationResult }>('InitiateAuth', {
    AuthFlow: 'REFRESH_TOKEN_AUTH',
    ClientId: clientId,
    AuthParameters: { REFRESH_TOKEN: refreshToken },
  });
  return tokensFrom(data.AuthenticationResult);
}

export async function signUp(email: string, password: string): Promise<void> {
  await call('SignUp', {
    ClientId: config.memberClientId,
    Username: email,
    Password: password,
    UserAttributes: [{ Name: 'email', Value: email }],
  });
}

export async function confirmSignUp(email: string, code: string): Promise<void> {
  await call('ConfirmSignUp', {
    ClientId: config.memberClientId,
    Username: email,
    ConfirmationCode: code,
  });
}

export async function resendCode(email: string): Promise<void> {
  await call('ResendConfirmationCode', { ClientId: config.memberClientId, Username: email });
}

export async function forgotPassword(email: string): Promise<void> {
  await call('ForgotPassword', { ClientId: config.memberClientId, Username: email });
}

export async function resetPassword(email: string, code: string, password: string): Promise<void> {
  await call('ConfirmForgotPassword', {
    ClientId: config.memberClientId,
    Username: email,
    ConfirmationCode: code,
    Password: password,
  });
}

export async function revoke(clientId: string, refreshToken: string): Promise<void> {
  await call('RevokeToken', { ClientId: clientId, Token: refreshToken });
}
