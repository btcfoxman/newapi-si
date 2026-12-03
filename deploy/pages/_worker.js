// Cloudflare Pages hosts the upstream UI. API requests retain the browser origin
// and cookies while the fixed upstream prevents this from becoming an open proxy.
const backendPath = /^\/(api|v1|v1beta|v1alpha|pg|mj|suno|kling|fal|upload)(\/|$)|^\/(fast|relax|turbo)\/mj(\/|$)/;

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    // Canonicalize before serving assets or issuing any session/API requests.
    if (url.hostname === 'newapi.si') {
      url.protocol = 'https:';
      url.hostname = 'www.newapi.si';
      url.port = '';
      return Response.redirect(url.toString(), 308);
    }
    if (!backendPath.test(url.pathname)) return env.ASSETS.fetch(request);

    const originHost = url.host;
    url.protocol = 'https:';
    url.hostname = 'api.newapi.si';
    url.port = '';
    const upstream = new Request(url, request);
    upstream.headers.set('X-Forwarded-Host', originHost);
    upstream.headers.set('X-Forwarded-Proto', 'https');
    upstream.headers.set('Cache-Control', 'no-store');
    return fetch(upstream, { redirect: 'manual', cf: { cacheTtl: 0, cacheEverything: false } });
  },
};
