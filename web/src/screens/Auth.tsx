import { useState, type ReactNode } from 'react';
import { Form, Link } from 'react-aria-components';
import { useNavigate, useSearchParams } from 'react-router';
import * as cognito from '../auth/cognito';
import { useSession } from '../auth/useSession';
import { Button } from '../components/Button';
import { Banner } from '../components/Feedback';
import { TextField } from '../components/Field';
import page from './Page.module.css';

const PASSWORD_HINT = 'At least 10 characters.';

function messageOf(error: unknown): string {
  return error instanceof cognito.SignInProblem
    ? error.message
    : 'Something went wrong. Try again.';
}

function AuthPage({
  title,
  intro,
  children,
}: {
  title: string;
  intro?: string;
  children: ReactNode;
}) {
  return (
    <div className={`${page.page} ${page.narrow}`}>
      <div className={page.sheet}>
        <h1>{title}</h1>
        {intro && <p className={page.muted}>{intro}</p>}
        {children}
      </div>
    </div>
  );
}

function useSubmit(action: () => Promise<void>) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const submit = (event: { preventDefault: () => void }): void => {
    event.preventDefault();
    setBusy(true);
    setProblem(null);
    action()
      .catch((error: unknown) => {
        setProblem(messageOf(error));
      })
      .finally(() => {
        setBusy(false);
      });
  };
  return { busy, problem, setProblem, submit };
}

export function SignIn() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [email, setEmail] = useState(params.get('email') ?? '');
  const [password, setPassword] = useState('');
  const { busy, problem, submit } = useSubmit(async () => {
    try {
      await signIn(email.trim(), password);
      void navigate('/bills');
    } catch (error) {
      if (error instanceof cognito.SignInProblem && error.code === 'UserNotConfirmedException') {
        void navigate(`/sign-up?step=confirm&email=${encodeURIComponent(email.trim())}`);
        return;
      }
      throw error;
    }
  });

  return (
    <AuthPage title="Sign in">
      {params.get('note') === 'confirmed' && (
        <Banner>Your email is confirmed. Sign in to carry on.</Banner>
      )}
      {params.get('note') === 'reset' && (
        <Banner>Your password is changed. Sign in with the new one.</Banner>
      )}
      {problem && (
        <Banner tone="problem" icon="alert">
          {problem}
        </Banner>
      )}
      <Form onSubmit={submit} className={page.prose}>
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          isRequired
          value={email}
          onChange={setEmail}
        />
        <TextField
          label="Password"
          type="password"
          autoComplete="current-password"
          isRequired
          value={password}
          onChange={setPassword}
        />
        <div className={page.actions}>
          <Button type="submit" variant="primary" isDisabled={busy}>
            {busy ? 'Signing in' : 'Sign in'}
          </Button>
          <Link href="/forgot-password">Forgot your password?</Link>
        </div>
      </Form>
      <p>
        New here? <Link href="/sign-up">Create an account</Link>, or go back and try it as a guest.
      </p>
    </AuthPage>
  );
}

export function SignUp() {
  const { signIn } = useSession();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const confirming = params.get('step') === 'confirm';
  const [email, setEmail] = useState(params.get('email') ?? '');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [resent, setResent] = useState(false);

  const create = useSubmit(async () => {
    await cognito.signUp(email.trim(), password);
    setParams({ step: 'confirm', email: email.trim() });
  });

  const confirm = useSubmit(async () => {
    await cognito.confirmSignUp(email.trim(), code.trim());
    if (password) {
      await signIn(email.trim(), password);
      void navigate('/bills');
    } else {
      void navigate(`/sign-in?note=confirmed&email=${encodeURIComponent(email.trim())}`);
    }
  });

  if (confirming) {
    return (
      <AuthPage
        title="Confirm your email"
        intro={`We sent a 6-digit code to ${email}. It can take a minute to arrive.`}
      >
        {resent && <Banner>We sent a new code. Use the newest one.</Banner>}
        {confirm.problem && (
          <Banner tone="problem" icon="alert">
            {confirm.problem}
          </Banner>
        )}
        <Form onSubmit={confirm.submit} className={page.prose}>
          <TextField
            label="Code"
            inputMode="numeric"
            autoComplete="one-time-code"
            isRequired
            value={code}
            onChange={setCode}
          />
          <div className={page.actions}>
            <Button type="submit" variant="primary" isDisabled={confirm.busy}>
              {confirm.busy ? 'Confirming' : 'Confirm email'}
            </Button>
            <Button
              variant="quiet"
              onPress={() => {
                cognito
                  .resendCode(email.trim())
                  .then(() => {
                    setResent(true);
                  })
                  .catch((error: unknown) => {
                    confirm.setProblem(messageOf(error));
                  });
              }}
            >
              Send a new code
            </Button>
          </div>
        </Form>
      </AuthPage>
    );
  }

  return (
    <AuthPage
      title="Create an account"
      intro="Keep your bills for as long as you like. You can delete everything at any time."
    >
      {create.problem && (
        <Banner tone="problem" icon="alert">
          {create.problem}
        </Banner>
      )}
      <Form onSubmit={create.submit} className={page.prose}>
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          isRequired
          value={email}
          onChange={setEmail}
        />
        <TextField
          label="Password"
          hint={PASSWORD_HINT}
          type="password"
          autoComplete="new-password"
          minLength={10}
          isRequired
          value={password}
          onChange={setPassword}
        />
        <div className={page.actions}>
          <Button type="submit" variant="primary" isDisabled={create.busy}>
            {create.busy ? 'Creating your account' : 'Create account'}
          </Button>
        </div>
      </Form>
      <p>
        Already have an account? <Link href="/sign-in">Sign in</Link>
      </p>
    </AuthPage>
  );
}

export function ForgotPassword() {
  const navigate = useNavigate();
  const [sent, setSent] = useState(false);
  const [email, setEmail] = useState('');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');

  const request = useSubmit(async () => {
    await cognito.forgotPassword(email.trim());
    setSent(true);
  });

  const reset = useSubmit(async () => {
    await cognito.resetPassword(email.trim(), code.trim(), password);
    void navigate(`/sign-in?note=reset&email=${encodeURIComponent(email.trim())}`);
  });

  if (sent) {
    return (
      <AuthPage
        title="Set a new password"
        intro={`If ${email} has an account, we sent it a 6-digit code.`}
      >
        {reset.problem && (
          <Banner tone="problem" icon="alert">
            {reset.problem}
          </Banner>
        )}
        <Form onSubmit={reset.submit} className={page.prose}>
          <TextField
            label="Code"
            inputMode="numeric"
            autoComplete="one-time-code"
            isRequired
            value={code}
            onChange={setCode}
          />
          <TextField
            label="New password"
            hint={PASSWORD_HINT}
            type="password"
            autoComplete="new-password"
            minLength={10}
            isRequired
            value={password}
            onChange={setPassword}
          />
          <div className={page.actions}>
            <Button type="submit" variant="primary" isDisabled={reset.busy}>
              {reset.busy ? 'Setting your password' : 'Set new password'}
            </Button>
          </div>
        </Form>
      </AuthPage>
    );
  }

  return (
    <AuthPage title="Forgot your password?" intro="We will email you a code to set a new one.">
      {request.problem && (
        <Banner tone="problem" icon="alert">
          {request.problem}
        </Banner>
      )}
      <Form onSubmit={request.submit} className={page.prose}>
        <TextField
          label="Email"
          type="email"
          autoComplete="email"
          isRequired
          value={email}
          onChange={setEmail}
        />
        <div className={page.actions}>
          <Button type="submit" variant="primary" isDisabled={request.busy}>
            {request.busy ? 'Sending the code' : 'Send reset code'}
          </Button>
          <Link href="/sign-in">Back to sign in</Link>
        </div>
      </Form>
    </AuthPage>
  );
}
