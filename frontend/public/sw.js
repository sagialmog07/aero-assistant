// Service worker: cache the app shell, never cache /api requests.
const CACHE = "aero-v4";

// On install: pre-cache the entry point.
self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.add("/")).then(() => self.skipWaiting()),
  );
});

// On activate: drop old caches and claim clients immediately.
self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

// Fetch: network-first for navigation and API; cache-first for static assets.
self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);

  // Never intercept API calls — always go to the network.
  if (url.pathname.startsWith("/api")) return;
  // The approval screen for an agent carries a one-time request in its address: not cached.
  if (url.pathname === "/connect-agent") return;

  // For same-origin requests, try network first then fall back to cache.
  if (url.origin === self.location.origin) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          // Only cache successful GET responses.
          if (event.request.method === "GET" && response.status === 200) {
            const clone = response.clone();
            caches.open(CACHE).then((cache) => cache.put(event.request, clone));
          }
          return response;
        })
        .catch(() => caches.match(event.request)),
    );
  }
});

// A push only says that something is new; the message itself is read inside the app.
self.addEventListener("push", (event) => {
  event.waitUntil(
    self.registration.showNotification("Aero-Assistant", {
      body: "יש לך הודעה חדשה",
      icon: "/icons/icon-192.png",
      tag: "aero-message",
      dir: "rtl",
      lang: "he",
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(
    self.clients.matchAll({ type: "window" }).then((open) => {
      const [first] = open;
      if (first) return first.navigate("/notifications").then((client) => client && client.focus());
      return self.clients.openWindow("/notifications");
    }),
  );
});
