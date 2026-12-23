// Keeps the app opening offline: the shell is cached, data.enc and past.enc are network-first
// with the last good copy as fallback. Bump VERSION when the shell changes.
const VERSION = "cirqa-v23";
const SHELL = ["./", "index.html", "manifest.webmanifest", "icon-180.png", "icon-512.png", ...["morning", "day", "evening", "night"].flatMap((k) => [`img/${k}.jpg`, `img/${k}-s.jpg`])];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL.map((u) => new Request(u, { cache: "reload" }))))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== VERSION).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin) return;
  const file = url.pathname.split("/").pop(), isData = file === "data.enc" || file === "past.enc";
  if (isData || e.request.mode === "navigate") {
    const name = isData ? file : "index.html";
    const net = fetch(isData ? e.request : new Request(url.href, { cache: "no-cache" })).then((r) => {
      if (r.ok) { const copy = r.clone(); caches.open(VERSION).then((c) => c.put(name, copy)); }
      return r;
    });
    // a weak connection must not leave an empty screen: after 10 seconds show the saved copy
    const late = new Promise((_, no) => setTimeout(() => no(new Error("slow")), 10e3));
    const saved = () => caches.match(name).then((hit) => (!hit ? net : !isData ? hit
      : hit.blob().then((b) => new Response(b, { headers: { "x-cirqa-saved": "1" } }))));
    e.respondWith(Promise.race([net, late]).catch(saved));
    return;
  }
  e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request)));
});
