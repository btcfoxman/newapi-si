import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

const source = await readFile(new URL('./_worker.js', import.meta.url), 'utf8');
const { default: worker } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);

test('API proxy preserves session, CSRF origin, request body and streaming response', async () => {
  const originalFetch = globalThis.fetch;
  const response = new Response('data: test\n\n', {
    headers: { 'Content-Type': 'text/event-stream', 'Set-Cookie': 'session=test; Secure; HttpOnly' },
  });
  globalThis.fetch = async (request, options) => {
    assert.equal(request.url, 'https://api.newapi.si/api/user/login?next=%2Fconsole');
    assert.equal(request.method, 'POST');
    assert.equal(request.headers.get('Cookie'), 'session=existing');
    assert.equal(request.headers.get('Origin'), 'https://www.newapi.si');
    assert.equal(request.headers.get('Authorization'), 'Bearer test-only');
    assert.equal(request.headers.get('X-Forwarded-Host'), 'www.newapi.si');
    assert.equal(await request.text(), '{"test":true}');
    assert.equal(options.redirect, 'manual');
    assert.equal(options.cf.cacheTtl, 0);
    return response;
  };
  try {
    const request = new Request('https://www.newapi.si/api/user/login?next=%2Fconsole', {
      method: 'POST',
      headers: { Cookie: 'session=existing', Origin: 'https://www.newapi.si', Authorization: 'Bearer test-only' },
      body: '{"test":true}',
    });
    assert.equal(await worker.fetch(request, {}), response);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('UI routes and static files stay on Pages', async () => {
  for (const path of ['/', '/console', '/sign-in', '/static/index.js', '/api-not-an-endpoint']) {
    const request = new Request(`https://newapi.si${path}`);
    const expected = new Response('static');
    const result = await worker.fetch(request, {
      ASSETS: { fetch: async (received) => { assert.equal(received, request); return expected; } },
    });
    assert.equal(result, expected);
  }
});
