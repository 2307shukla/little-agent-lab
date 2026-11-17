// Little Agent Lab service worker. It makes the app installable and shows a clear message
// when the PC running the app can't be reached. It never caches answers, documents or API
// calls: everything private stays on the server and is always fetched fresh.
const VERSION = "lal-sw-1";
const SHELL = ["/icon-192.png", "/icon-512.png"];

const OFFLINE_PAGE = `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Little Agent Lab</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;font-family:system-ui,sans-serif;background:#f7f8f4;color:#152322}
@media(prefers-color-scheme:dark){body{background:#111815;color:#e4ece6}}main{max-width:320px;padding:24px;text-align:center}
img{width:64px;height:64px;border-radius:14px}h1{font-size:18px;margin:16px 0 8px}p{font-size:14px;line-height:1.5;opacity:.75}
button{margin-top:12px;border:0;border-radius:20px;padding:10px 18px;background:#183e37;color:#fff;font-size:14px}</style></head>
<body><main><img src="/icon-192.png" alt=""><h1>Can't reach your PC</h1>
<p>Little Agent Lab runs on your computer. Check that it is switched on, Docker is running and your phone is on the same Wi-Fi.</p>
<button onclick="location.reload()">Try again</button></main></body></html>`;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((cache) => cache.addAll(SHELL)).catch(() => {}));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k)))));
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;               // questions, uploads: straight to the network
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).catch(() => new Response(OFFLINE_PAGE, { headers: { "Content-Type": "text/html; charset=utf-8" } })));
    return;
  }
  const url = new URL(request.url);
  if (url.origin === self.location.origin && SHELL.includes(url.pathname)) {
    event.respondWith(caches.match(request).then((hit) => hit || fetch(request)));
  }
});
