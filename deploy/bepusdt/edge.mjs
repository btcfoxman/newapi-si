// Cloudflare Worker. Only the HTTP route for the API uses this script.
// HTTPS API traffic goes straight from cloudflared to the IAPI container.
const checkout = 'pay.iapi.si'
const admin = 'bepusdt.iapi.si'
const publicFiles = /^\/checkout\/official\/assets\/[A-Za-z0-9_./-]+$/
const adminFiles = /^\/secure\/assets\/[A-Za-z0-9_./-]+$/
const adminAPI = /^\/api\/(auth|conf|wallet|order|rate|dashboard)\/[a-z_]+$/

function deny(status = 404) {
  return new Response(null, {status, headers: {'Cache-Control': 'no-store'}})
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    const host = url.host
    const path = url.pathname
    const method = request.method
    const manage = host === admin
    if (host === 'api.iapi.si' && url.protocol === 'http:') {
      url.protocol = 'https:'
      return Response.redirect(url, 308)
    }
    if (url.protocol !== 'https:' || (!manage && host !== checkout)) return deny()
    if (path.includes('%') || path.includes('//') || path.includes('..')) return deny()

    const read = method === 'GET' || method === 'HEAD'
    const post = method === 'POST'
    const headers = new Headers()
    for (const key of ['accept', 'content-type', 'accept-language']) {
      if (request.headers.has(key)) headers.set(key, request.headers.get(key))
    }
    headers.set('X-Forwarded-Proto', 'https')
    const ip = request.headers.get('CF-Connecting-IP')
    if (ip) headers.set('X-Forwarded-For', ip)

    let target = path
    if (manage) {
      if (!(Date.now() < Number(env.ADMIN_UNTIL))) return deny()
      if (env.ENTRY && path === env.ENTRY && method === 'GET') {
        target = env.PRIVATE_PATH
      } else {
        const session = request.headers.get('cookie')?.match(/(?:^|;\s*)session=([^;]+)/)
        if (!session) return deny()
        if (!(read && (path === '/' || adminFiles.test(path))) &&
            !((read || post) && adminAPI.test(path))) return deny()
        if (post && request.headers.get('Origin') !== url.origin) return deny(403)
        if (post && path === '/api/auth/login') {
          if (!(await env.LOGIN_LIMIT.limit({key: ip || 'unknown'})).success) return deny(429)
        }
        headers.set('Cookie', 'session=' + session[1])
        const auth = request.headers.get('authorization')
        if (auth) headers.set('Authorization', auth)
      }
    } else {
      const page = /^\/pay\/checkout\/[a-zA-Z0-9_-]+$/.test(path)
      if (!(read && (page || publicFiles.test(path))) &&
          !(post && (path === '/submit.php' || path === '/api/v1/pay/info'))) return deny()
    }

    let body
    if (post) {
      const size = manage ? 262144 : 16384
      const length = request.headers.get('content-length')
      if (!length || !/^\d+$/.test(length)) return deny(411)
      if (Number(length) > size) return deny(413)
      body = await request.arrayBuffer()
      if (body.byteLength > size) return deny(413)
    }
    const origin = await env.GATEWAY.fetch('http://' + host + target + url.search,
      {method, headers, body, redirect: 'manual'})
    const out = new Headers(origin.headers)
    out.delete('Payment-Gateway')
    out.delete('Set-Cookie')
    const cookie = origin.headers.get('set-cookie')
    if (manage && cookie?.startsWith('session=')) {
      out.set('Set-Cookie', cookie + '; Secure')
    }
    out.set('Cache-Control', 'private, no-store')
    out.set('Referrer-Policy', 'no-referrer')
    out.set('X-Content-Type-Options', 'nosniff')
    out.set('X-Frame-Options', 'DENY')
    out.set('X-Robots-Tag', 'noindex, nofollow')
    out.set('Strict-Transport-Security', 'max-age=31536000')
    if (!manage) {
      out.set('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
    }
    const response = new Response(origin.body, {status: origin.status, headers: out})
    if (manage && path === '/' && origin.headers.get('content-type')?.includes('text/html')) {
      // The upstream admin bundle references a stylesheet missing from its embedded files.
      return new HTMLRewriter()
        .on('link[href="/assets/css/loading.css"]', {element(link) { link.remove() }})
        .transform(response)
    }
    return response
  }
}
