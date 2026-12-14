// Cloudflare Pages hosts the upstream UI. API requests retain the browser origin
// and cookies while the fixed upstream prevents this from becoming an open proxy.
const backendPath = /^\/(api|v1|v1beta|v1alpha|pg|mj|suno|kling|fal|upload)(\/|$)|^\/(fast|relax|turbo)\/mj(\/|$)/;

const aliases = new Set([
  'newapi.si',
  'www.newapi.si',
  'overseasapi.com',
  'www.overseasapi.com',
  'www.iapi.si',
]);

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // Canonicalize before serving assets or issuing any session/API requests.
    if (aliases.has(url.hostname) || (url.hostname === 'iapi.si' && url.protocol !== 'https:')) {
      url.protocol = 'https:';
      url.hostname = 'iapi.si';
      url.port = '';
      return Response.redirect(url.toString(), 308);
    }
    if (!backendPath.test(url.pathname)) {
      return env.ASSETS ? env.ASSETS.fetch(request) : new Response(null, { status: 404 });
    }

    const originHost = url.host;
    url.protocol = 'https:';
    url.hostname = 'api.iapi.si';
    url.port = '';
    const upstream = new Request(url, request);
    // The iapi.si/api/* route runs in the same zone as the API. Only use
    // Cloudflare's visitor address, never a proxy chain supplied by the caller.
    const visitor = request.headers.get('CF-Connecting-IP');
    upstream.headers.delete('Forwarded');
    upstream.headers.delete('X-Forwarded-For');
    upstream.headers.delete('X-Real-IP');
    if (visitor) upstream.headers.set('X-Real-IP', visitor);
    upstream.headers.set('X-Forwarded-Host', originHost);
    upstream.headers.set('X-Forwarded-Proto', 'https');
    upstream.headers.set('Cache-Control', 'no-store');
    return fetch(upstream, { redirect: 'manual', cf: { cacheTtl: 0, cacheEverything: false } });
  },
};
