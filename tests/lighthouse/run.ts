/**
 * Lighthouse, mobile settings, on the production build served locally with the
 * Content-Security-Policy (start it with e2e/serve.sh). Fails below the brief's targets:
 * performance 90, accessibility 100, best practices 95, layout shift under 0.1.
 * Reports go to lighthouse/reports/ (not committed). These are local numbers, not the live site's.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { chromium } from '@playwright/test';
import * as chromeLauncher from 'chrome-launcher';
import lighthouse from 'lighthouse';

const BASE = process.env.LIGHTHOUSE_BASE ?? 'http://127.0.0.1:4174';
const PAGES = ['/', '/sign-in', '/privacy', '/behind-the-scenes'];
const OUT = join(import.meta.dirname, 'reports');
const RUNS = 3; // the median run of three, as Lighthouse advises for variable scores

interface Scores {
  performance: number;
  accessibility: number;
  bestPractices: number;
  lcpMs: number;
  cls: number;
}

function median(runs: Scores[]): Scores {
  const sorted = [...runs].sort((a, b) => a.performance - b.performance);
  const middle = sorted[Math.floor(sorted.length / 2)];
  if (!middle) throw new Error('no Lighthouse runs');
  return middle;
}

mkdirSync(OUT, { recursive: true });
const chrome = await chromeLauncher.launch({
  chromePath: chromium.executablePath(),
  chromeFlags: ['--headless=new', '--no-sandbox'],
});
const failures: string[] = [];
try {
  for (const path of PAGES) {
    const runs: Scores[] = [];
    for (let run = 1; run <= RUNS; run += 1) {
      const result = await lighthouse(`${BASE}${path}`, {
        port: chrome.port,
        output: 'json',
        onlyCategories: ['performance', 'accessibility', 'best-practices'],
      });
      if (!result) throw new Error(`Lighthouse returned nothing for ${path}`);
      const { categories, audits } = result.lhr;
      const name = path === '/' ? 'start' : path.slice(1);
      writeFileSync(join(OUT, `${name}-${String(run)}.json`), JSON.stringify(result.lhr));
      runs.push({
        performance: Math.round((categories.performance?.score ?? 0) * 100),
        accessibility: Math.round((categories.accessibility?.score ?? 0) * 100),
        bestPractices: Math.round((categories['best-practices']?.score ?? 0) * 100),
        lcpMs: Math.round(audits['largest-contentful-paint']?.numericValue ?? 0),
        cls: audits['cumulative-layout-shift']?.numericValue ?? 0,
      });
    }
    const s = median(runs);
    console.log(
      `${path.padEnd(20)} performance ${String(s.performance)}  accessibility ${String(s.accessibility)}  ` +
        `best practices ${String(s.bestPractices)}  LCP ${(s.lcpMs / 1000).toFixed(1)} s  CLS ${s.cls.toFixed(3)}`,
    );
    if (s.performance < 90) failures.push(`${path}: performance ${String(s.performance)} < 90`);
    if (s.accessibility < 100)
      failures.push(`${path}: accessibility ${String(s.accessibility)} < 100`);
    if (s.bestPractices < 95)
      failures.push(`${path}: best practices ${String(s.bestPractices)} < 95`);
    if (s.cls >= 0.1) failures.push(`${path}: layout shift ${s.cls.toFixed(3)} is not under 0.1`);
  }
} finally {
  chrome.kill();
}
if (failures.length > 0) {
  console.error(`Below target:\n${failures.join('\n')}`);
  process.exit(1);
}
