// Yalnız kabuk önbelleği: canlı veri (/api) asla önbelleğe alınmaz.
const C = 'panel-kurt-kartal-v5', SHELL = ['/', '/app.js', '/style.css', '/live.css', '/icon.svg', '/manifest.webmanifest'];
self.addEventListener('install', e => e.waitUntil(caches.open(C).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())));
self.addEventListener('activate', e => e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== C).map(k => caches.delete(k))))));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (u.pathname.startsWith('/api') || u.search) return;
  e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
});
