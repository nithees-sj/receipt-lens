import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import react from '@vitejs/plugin-react';
import type { Plugin } from 'vite';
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

export default defineConfig(({ mode }) => ({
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
    proxy: {
      '/api': 'http://127.0.0.1:5200',
    },
  },
  preview: {
    port: 4173,
    strictPort: true,
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}'],
  },
}));
