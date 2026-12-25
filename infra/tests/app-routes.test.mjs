// The CloudFront Function that serves index.html for app routes. Run: node --test infra/tests
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const code = readFileSync(new URL('../app-routes.js', import.meta.url), 'utf8');
const context = vm.createContext({});
vm.runInContext(code, context);

const served = (uri) => context.handler({ request: { uri, headers: {} } }).uri;

test('app routes get the app', () => {
  for (const uri of ['/', '/bills', '/bills/01JABCDEF', '/spending/2026-12', '/sign-in/', '/x.y/z']) {
    assert.equal(served(uri), '/index.html', uri);
  }
});

test('files pass through', () => {
  for (const uri of ['/assets/index-abc123.js', '/samples/try/01-nandini-fruits.jpg', '/favicon.svg']) {
    assert.equal(served(uri), uri);
  }
});
