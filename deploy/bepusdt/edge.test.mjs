import assert from 'node:assert/strict'
import test from 'node:test'
import worker from './edge.mjs'

const admin = 'https://bepusdt.iapi.si'
const pay = 'https://pay.iapi.si'
const session = {cookie: 'session=fixture; other=test', authorization: 'fixture'}
const env = {
  ENTRY: '/private-test', PRIVATE_PATH: '/original', ADMIN_UNTIL: Date.now() + 60000,
  GATEWAY: {fetch(url, init) {
    return Response.json({url, headers: Object.fromEntries(init.headers)}, {
      headers: {'Set-Cookie': 'session=fixture; HttpOnly; SameSite=Strict', 'Payment-Gateway': 'internal'}
    })
  }},
  LOGIN_LIMIT: {limit: async () => ({success: false})}
}
const run = (url, headers = {}, method = 'GET', config = env) =>
  worker.fetch(new Request(url, {headers, method}), config)

test('API redirects preserve the original query and path', async () => {
  const r = await run('http://api.iapi.si/api/status?a=1')
  assert.equal(r.status, 308)
  assert.equal(r.headers.get('location'), 'https://api.iapi.si/api/status?a=1')
})
test('checkout strips admin headers and rejects management and unrelated paths', async () => {
  for (const path of ['/', '/private-test', '/api/auth/info', '/api/wallet/list',
    '/secure/assets/app.js', '/api/v1/pay/update-order', '/checkout/official/assets/a%2fb']) {
    assert.equal((await run(pay + path, session)).status, 404)
  }
  const r = await run(pay + '/pay/checkout/test', session)
  assert.equal(r.status, 200)
  assert.ok(!r.headers.has('set-cookie') && !r.headers.has('payment-gateway'))
  const {headers} = await r.json()
  assert.ok(!headers.cookie && !headers.authorization)
  assert.equal((await run(pay + '/submit.php', {'content-length':'17000'}, 'POST')).status, 413)
  assert.equal((await run(pay + '/submit.php', {'content-length':'0'}, 'POST')).status, 200)
})
test('private entry expires even for existing sessions and requires HTTPS', async () => {
  const r = await run(admin + env.ENTRY)
  assert.equal((await r.json()).url, 'http://bepusdt.iapi.si/original')
  assert.match(r.headers.get('set-cookie'), /; Secure/)
  for (const url of [admin + env.ENTRY, admin + '/', admin + '/api/auth/info']) {
    for (const until of [0, undefined, 'invalid']) {
      assert.equal((await run(url, session, 'GET', {...env, ADMIN_UNTIL: until})).status, 404)
    }
  }
  assert.equal((await run('http://bepusdt.iapi.si' + env.ENTRY)).status, 404)
  assert.equal((await run(admin + '/original', session)).status, 404)
  assert.equal((await run(admin + '/api/auth/info')).status, 404)
  assert.equal((await run(admin + '/api/auth/info', session)).status, 200)
  assert.equal((await run(admin + '/api/auth/login', session, 'POST')).status, 403)
  assert.equal((await run(admin + '/api/auth/login', {...session, origin:admin}, 'POST')).status, 429)
})
