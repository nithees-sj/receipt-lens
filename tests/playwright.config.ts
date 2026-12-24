import { defineConfig, devices } from '@playwright/test';

/**
 * Browser tests. The design project runs against the mock build, so every
 * screen and state can be checked without a backend.
 */
export default defineConfig({
  testDir: '.',
  outputDir: '../.playwright/results',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:4173',
    locale: 'en-IN',
    timezoneId: 'Asia/Kolkata',
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'design',
      testMatch: 'design/**/*.spec.ts',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: {
    command:
      'npm run build:mock --workspace web && npm run preview:mock --workspace web -- --host 127.0.0.1',
    cwd: '..',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
});
