import { defineConfig, devices } from '@playwright/test';

/**
 * End-to-end tests of the whole app on this computer: the production build of the website, the
 * API, the worker and moto in place of AWS (e2e/serve.sh starts them). Each test starts its own
 * session, so tests run in parallel. Every test runs at phone and desktop sizes.
 */
export default defineConfig({
  testDir: 'e2e',
  outputDir: '../.playwright/e2e-results',
  fullyParallel: true,
  workers: process.env.CI ? 2 : 4,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list']],
  timeout: 60_000,
  expect: { timeout: 15_000 },
  use: {
    baseURL: 'http://127.0.0.1:4174',
    locale: 'en-IN',
    timezoneId: 'Asia/Kolkata',
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'phone', use: { ...devices['Pixel 7'], viewport: { width: 360, height: 780 } } },
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } },
    },
  ],
  webServer: {
    command: './e2e/serve.sh',
    url: 'http://127.0.0.1:4174',
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
    stdout: 'ignore',
    stderr: 'pipe',
  },
});
