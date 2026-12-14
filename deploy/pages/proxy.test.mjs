import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { test } from 'node:test';

const source = await readFile(new URL('./_worker.js', import.meta.url), 'utf8');
const { default: worker } = await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);

test('website aliases redirect directly to HTTPS before serving assets or contacting the API', async () => {
  const originalFetch = globalThis.fetch;
  const unexpectedFetch = () => { throw new Error('redirect must not serve assets or contact upstream'); };
  globalThis.fetch = unexpectedFetch;
  try {
    const origins = ['http://iapi.si'];
    for (const host of ['newapi.si', 'www.newapi.si', 'overseasapi.com', 'www.overseasapi.com', 'www.iapi.si']) {
      origins.push(`http://${host}`, `https://${host}`);
    }
    for (const origin of origins) {
      for (const path of ['/', '/sign-in?redirect=%2Fdashboard%2Foverview', '/dashboard/overview?a=1&a=2', '/assets/logo.webp', '/v1/models', '//example.org/path']) {
        const request = new Request(origin + path);
        const result = await worker.fetch(request, { ASSETS: { fetch: unexpectedFetch } });
        assert.equal(result.status, 308);
        assert.equal(result.headers.get('Location'), `https://iapi.si${path}`);
        assert.equal(result.headers.has('Set-Cookie'), false);
      }
      const request = new Request(origin + '/api/user/login', { method: 'POST', body: '{"test":true}' });
      const result = await worker.fetch(request, {});
      assert.equal(result.status, 308);
      assert.equal(result.headers.get('Location'), 'https://iapi.si/api/user/login');
      assert.equal(request.bodyUsed, false);
    }
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('Pages routes include frontend requests so alias login pages cannot bypass canonicalization', async () => {
  const routes = JSON.parse(await readFile(new URL('./_routes.json', import.meta.url), 'utf8'));
  assert.deepEqual(routes.include, ['/*']);
  assert.deepEqual(routes.exclude, []);
});

test('API proxy preserves session, CSRF origin, request body and streaming response', async () => {
  const originalFetch = globalThis.fetch;
  const response = new Response('data: test\n\n', {
    headers: { 'Content-Type': 'text/event-stream', 'Set-Cookie': 'session=test; Secure; HttpOnly' },
  });
  globalThis.fetch = async (request, options) => {
    assert.equal(request.url, 'https://api.iapi.si/api/user/login?next=%2Fconsole');
    assert.equal(request.method, 'POST');
    assert.equal(request.headers.get('Cookie'), 'session=existing');
    assert.equal(request.headers.get('Origin'), 'https://iapi.si');
    assert.equal(request.headers.get('Authorization'), 'Bearer test-only');
    assert.equal(request.headers.get('X-Forwarded-Host'), 'iapi.si');
    assert.equal(request.headers.get('X-Real-IP'), '2001:db8::1');
    assert.equal(request.headers.has('X-Forwarded-For'), false);
    assert.equal(request.headers.has('Forwarded'), false);
    assert.equal(await request.text(), '{"test":true}');
    assert.equal(options.redirect, 'manual');
    assert.equal(options.cf.cacheTtl, 0);
    return response;
  };
  try {
    const request = new Request('https://iapi.si/api/user/login?next=%2Fconsole', {
      method: 'POST',
      headers: {
        Cookie: 'session=existing', Origin: 'https://iapi.si', Authorization: 'Bearer test-only',
        'CF-Connecting-IP': '2001:db8::1', 'X-Real-IP': '192.0.2.9',
        'X-Forwarded-For': '192.0.2.7', Forwarded: 'for=192.0.2.8',
      },
      body: '{"test":true}',
    });
    assert.equal(await worker.fetch(request, {}), response);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('console and model relay routes keep caller identity separate and never replay a rejected submission', async () => {
  const routes = JSON.parse(await readFile(new URL('./worker-routes.json', import.meta.url), 'utf8'));
  const prefixes = ['api', 'v1', 'v1beta', 'v1alpha', 'pg', 'mj', 'fast/mj', 'relax/mj',
    'turbo/mj', 'suno', 'kling', 'fal', 'upload'];
  assert.deepEqual(routes.toSorted(), prefixes.map(prefix => `iapi.si/${prefix}/*`).sort());
  const originalFetch = globalThis.fetch;
  const rejected = new Response(null, { status: 429, headers: { 'Retry-After': '10' } });
  const forwarded = [];
  globalThis.fetch = async request => {
    forwarded.push([request.url, request.headers.get('X-Real-IP')]);
    assert.equal(request.headers.get('Authorization'), 'Bearer test-only');
    assert.equal(request.headers.has('X-Forwarded-For'), false);
    return rejected;
  };
  try {
    const expected = [];
    for (const prefix of prefixes) {
      for (const ip of ['192.0.2.10', '2001:db8::2']) {
        const path = `/${prefix}/models?version=test`;
        const request = new Request('https://iapi.si' + path, {
          method: 'POST',
          headers: {
            Authorization: 'Bearer test-only', 'CF-Connecting-IP': ip,
            'X-Real-IP': '192.0.2.99', 'X-Forwarded-For': '192.0.2.99',
          },
          body: '{}',
        });
        const response = await worker.fetch(request, {});
        assert.equal(response.status, 429);
        assert.equal(response.headers.get('Retry-After'), '10');
        expected.push(['https://api.iapi.si' + path, ip]);
      }
    }
    assert.deepEqual(forwarded, expected);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('UI routes and static files stay on Pages', async () => {
  for (const path of ['/', '/console', '/sign-in', '/static/index.js', '/api-not-an-endpoint']) {
    const request = new Request(`https://iapi.si${path}`);
    const expected = new Response('static');
    const result = await worker.fetch(request, {
      ASSETS: { fetch: async (received) => { assert.equal(received, request); return expected; } },
    });
    assert.equal(result, expected);
  }
});
