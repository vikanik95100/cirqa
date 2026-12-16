// Keeps the app opening offline: the shell is cached, data.enc and past.enc are network-first
// with the last good copy as fallback. Bump VERSION when the shell changes.
const VERSION = "cirqa-v10";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-512.png", "scene.js"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const file = url.pathname.split("/").pop(), isData = file === "data.enc" || file === "past.enc";
  if (isData || e.request.mode === "navigate") {
    e.respondWith(fetch(e.request).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(isData ? file : "index.html", copy)); }
      return r;
    }).catch(() => caches.match(isData ? file : "index.html")));
    return;
  }
  e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request)));
});
