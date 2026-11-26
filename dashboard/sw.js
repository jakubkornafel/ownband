// OwnBand service worker: app shell from cache, data network-first.
const V = 'ownband-v1';
const SHELL = ['./', 'index.html', 'css/app.css', 'js/app.js', 'js/charts.js', 'js/data.js', 'js/format.js', 'js/recovery.js', 'js/i18n.js', 'js/coach.js', 'js/brand.js',
  'manifest.webmanifest', 'icons/icon.svg', 'icons/icon-192.png', 'vendor/fonts/inter-latin-opsz-normal.woff2', 'vendor/fonts/inter-latin-ext-opsz-normal.woff2'];
self.addEventListener('install', (e) => { e.waitUntil(caches.open(V).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== V).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || u.pathname.includes('/api/')) return;
  const isData = /\/(data|sample)\/[^/]+\.json$/.test(u.pathname);
  const isCode = /\.(js|css|html)$/.test(u.pathname) || u.pathname.endsWith('/');
  if (isData || isCode) {
    // network first (fresh data/code), cache as offline fallback
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok) { const cp = r.clone(); caches.open(V).then((c) => c.put(e.request, cp)); }
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })));
    return;
  }
  e.respondWith(caches.match(e.request).then((m) => m || fetch(e.request)));
});
