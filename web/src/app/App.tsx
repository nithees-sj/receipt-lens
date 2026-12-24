import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { lazy, Suspense, type ReactNode } from 'react';
import { RouterProvider as AriaRouterProvider } from 'react-aria-components';
import {
  createBrowserRouter,
  Navigate,
  Outlet,
  RouterProvider,
  ScrollRestoration,
  useHref,
  useNavigate,
  type NavigateOptions,
} from 'react-router';
import { ApiProblem } from '../api/client';
import { SessionProvider } from '../auth/session';
import { useSession } from '../auth/useSession';
import { AppShell } from '../components/AppShell';
import { Skeleton } from '../components/Feedback';
import { UploadsProvider } from '../hooks/uploads';
import { Start } from '../screens/Start';

declare module 'react-aria-components' {
  interface RouterConfig {
    routerOptions: NavigateOptions;
  }
}

const Bills = lazy(() => import('../screens/Bills').then((m) => ({ default: m.Bills })));
const BillDetail = lazy(() =>
  import('../screens/BillDetail').then((m) => ({ default: m.BillDetail })),
);
const Spending = lazy(() => import('../screens/Spending').then((m) => ({ default: m.Spending })));
const Account = lazy(() => import('../screens/Account').then((m) => ({ default: m.Account })));
const BehindTheScenes = lazy(() =>
  import('../screens/BehindTheScenes').then((m) => ({ default: m.BehindTheScenes })),
);
const Privacy = lazy(() => import('../screens/Privacy').then((m) => ({ default: m.Privacy })));
const NotFound = lazy(() => import('../screens/NotFound').then((m) => ({ default: m.NotFound })));
const SignIn = lazy(() => import('../screens/Auth').then((m) => ({ default: m.SignIn })));
const SignUp = lazy(() => import('../screens/Auth').then((m) => ({ default: m.SignUp })));
const ForgotPassword = lazy(() =>
  import('../screens/Auth').then((m) => ({ default: m.ForgotPassword })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      // A missing or forbidden item will not appear by asking again.
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiProblem && error.status >= 400 && error.status < 500),
    },
  },
});

function Loading() {
  return (
    <div role="status" style={{ padding: '2rem' }}>
      <span className="visually-hidden">Loading</span>
      <Skeleton width="30%" height="1.75rem" />
    </div>
  );
}

function Layout() {
  const navigate = useNavigate();
  return (
    <AriaRouterProvider navigate={(to, options) => void navigate(to, options)} useHref={useHref}>
      <SessionProvider>
        <UploadsProvider>
          <AppShell>
            <Suspense fallback={<Loading />}>
              <Outlet />
            </Suspense>
          </AppShell>
        </UploadsProvider>
      </SessionProvider>
      <ScrollRestoration />
    </AriaRouterProvider>
  );
}

function Private({ children }: { children: ReactNode }) {
  const { status } = useSession();
  return status === 'signed-in' ? children : <Navigate to="/" replace />;
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/', element: <Start /> },
      { path: '/sign-in', element: <SignIn /> },
      { path: '/sign-up', element: <SignUp /> },
      { path: '/forgot-password', element: <ForgotPassword /> },
      { path: '/behind-the-scenes', element: <BehindTheScenes /> },
      { path: '/privacy', element: <Privacy /> },
      {
        path: '/bills',
        element: (
          <Private>
            <Bills />
          </Private>
        ),
        children: [{ path: ':billId', element: <BillDetail /> }],
      },
      {
        path: '/spending/:month?',
        element: (
          <Private>
            <Spending />
          </Private>
        ),
      },
      {
        path: '/account',
        element: (
          <Private>
            <Account />
          </Private>
        ),
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}
