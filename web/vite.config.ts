import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import react from '@vitejs/plugin-react';
import { loadEnv, type Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

const require = createRequire(import.meta.url);

/**
 * Serves Mock Service Worker's script only in mock mode, so it never ships in
 * a real build. Mock mode lets the design be reviewed without any backend.
 */
function mockServiceWorker(): Plugin {
  const script = (): string => readFileSync(require.resolve('msw/mockServiceWorker.js'), 'utf8');
  const serve = (
    req: { url?: string },
    res: { setHeader: (k: string, v: string) => void; end: (b: string) => void },
    next: () => void,
  ): void => {
    if (req.url !== '/mockServiceWorker.js') {
      next();
      return;
    }
    res.setHeader('Content-Type', 'text/javascript');
    res.end(script());
  };
  return {
    name: 'receipt-lens-mock-service-worker',
    configureServer: (server) => {
      server.middlewares.use(serve);
    },
    configurePreviewServer: (server) => {
      server.middlewares.use(serve);
    },
  };
}

/**
 * The Content-Security-Policy, from csp.json, which Terraform also reads for CloudFront. `outside`
 * replaces OUTSIDE: where photos are uploaded to and shown from, and the sign-in service. The two
 * style hashes allow the two small <style> elements React Aria adds (csp.test.ts checks them).
 * The end-to-end tests serve the build with this policy, so anything it blocks fails a test here.
 */
export function contentSecurityPolicy(outside: readonly string[]): string {
  const policy = JSON.parse(readFileSync(new URL('csp.json', import.meta.url), 'utf8')) as Record<
    string,
    string[]
  >;
  return Object.entries(policy)
    .map(([name, sources]) =>
      [name, ...sources.flatMap((s) => (s === 'OUTSIDE' ? outside : [s]))].join(' '),
    )
    .join('; ');
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, import.meta.dirname, ['VITE_', 'LOCAL_']);
  const api = process.env.API_TARGET ?? 'http://127.0.0.1:5200';
  // Local runs only: moto stands in for S3 and Cognito (see api/src/receipt_lens/local/server.py).
  const localAws: string | undefined = env.LOCAL_AWS_URL;
  const proxy = {
    '/api': api,
    ...(localAws && {
      '/local-sign-in': {
        target: localAws,
        rewrite: (path: string) => path.replace(/^\/local-sign-in/, ''),
      },
    }),
  };
  return {
    plugins: [react(), ...(mode === 'mock' ? [mockServiceWorker()] : [])],
    build: {
      outDir: mode === 'mock' ? 'dist-mock' : 'dist',
      // The polyfill is an inline script, which the Content-Security-Policy forbids.
      modulePreload: { polyfill: false },
      sourcemap: false,
    },
    server: {
      port: 5173,
      strictPort: true,
      proxy,
    },
    preview: {
      port: 4173,
      strictPort: true,
      proxy,
      headers:
        mode === 'e2e' && localAws
          ? { 'Content-Security-Policy': contentSecurityPolicy([localAws]) }
          : {},
    },
    test: {
      environment: 'jsdom',
      include: ['src/**/*.test.{ts,tsx}', 'csp.test.ts'],
    },
  };
});
