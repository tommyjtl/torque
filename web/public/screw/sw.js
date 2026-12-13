const root = new URL("./", self.location.href);
const prefix = "torque-screw-atlas:" + root.pathname + ":";
const CACHE = prefix + "v4";
const shell = new URL("index.html", root);
const files = [
  "index.html",
  "atlas.css",
  "lessons.js",
  "atlas.js",
  "guide.css",
  "choices.js",
  "guide.js",
  "guide.html",
  "manifest.webmanifest",
  "assets/viewer.js",
  "assets/inter.woff2",
  "assets/icon.svg",
  "assets/icon-192.png",
  "assets/icon-512.png",
];
self.addEventListener("install", (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      await cache.addAll(
        files.map(
          (path) => new Request(new URL(path, root), { cache: "reload" }),
        ),
      );
      await self.skipWaiting();
    })(),
  );
});
self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys())
        if (name.startsWith(prefix) && name !== CACHE)
          await caches.delete(name);
      await self.clients.claim();
    })(),
  );
});
self.addEventListener("fetch", (event) => {
  const request = event.request,
    url = new URL(request.url);
  if (request.method !== "GET" || !url.href.startsWith(root.href)) return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(CACHE);
      const entry =
        request.mode === "navigate" &&
        (url.pathname === root.pathname || url.pathname === shell.pathname)
          ? shell
          : request;
      return (await cache.match(entry)) || fetch(request);
    })(),
  );
});
