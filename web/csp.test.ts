import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { describe, expect, it } from 'vitest';
import policy from './csp.json' with { type: 'json' };

/**
 * React Aria adds two <style> elements while the app runs. The Content-Security-Policy allows
 * exactly those two by their hashes, because static hosting cannot give each page a nonce. If an
 * upgrade changes either text, this test fails: put the new hash printed here into csp.json.
 */
const root = dirname(createRequire(import.meta.url).resolve('react-aria/package.json'));
const source = (file: string): string => readFileSync(join(root, 'dist/private', file), 'utf8');

function styleText(code: string): string {
  const found = /style\.textContent = `([\s\S]*?)`\.trim\(\)/.exec(code);
  if (!found?.[1]) throw new Error('React Aria no longer adds its style the way this test expects');
  return found[1];
}

const hash = (text: string): string =>
  `'sha256-${createHash('sha256').update(text.trim()).digest('base64')}'`;

describe('the Content-Security-Policy', () => {
  it('allows the style React Aria adds for presses on touch screens', () => {
    const code = source('interactions/usePress.mjs');
    const attribute = /PRESSABLE_ATTRIBUTE = '([^']+)'/.exec(code)?.[1] ?? 'missing';
    const text = styleText(code).replace(/\$\{[^}]*PRESSABLE_ATTRIBUTE\}/, attribute);
    expect(policy['style-src']).toContain(hash(text));
  });

  it('allows the style React Aria adds on iPhones while a dialog is open', () => {
    expect(policy['style-src']).toContain(hash(styleText(source('overlays/usePreventScroll.mjs'))));
  });

  it('allows no inline scripts and no other sites', () => {
    expect(policy['script-src']).toEqual(["'self'"]);
    expect(policy['default-src']).toEqual(["'self'"]);
    expect(policy['frame-ancestors']).toEqual(["'none'"]);
  });
});
