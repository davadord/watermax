// Service worker mínimo del Cotizador Watermax (sprint 5).
// No guarda cotizaciones ni datos: solo muestra una página amable cuando no
// hay señal, en lugar del error del navegador. Trabajar sin señal es la fase 2.
const CACHE = 'wm-cotizador-v1';
const OFFLINE = '{{ offline }}';

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((c) => c.add(OFFLINE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((claves) => Promise.all(claves.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;  // todo lo demás va directo a la red
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});
