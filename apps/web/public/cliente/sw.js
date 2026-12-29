/* eslint-env serviceworker, browser */
/*
 * Service worker do canal público /cliente/.
 * Regras espelhadas em lib/pwa.ts#shouldBypassServiceWorkerCache:
 * - nunca cacheia /api/, non-GET, cross-origin, RSC, URLs com token (?t=,
 *   token, booking_token, session_token, _rsc) ou caminho de agendamento;
 * - navegação é network-first e nunca grava HTML em cache;
 * - cache-first somente para /_next/static/ e /icons/, apenas respostas 2xx.
 */

const STATIC_CACHE = "major-cliente-static-v1";
const CACHEABLE_PREFIXES = ["/_next/static/", "/icons/"];
const TOKEN_QUERY_KEYS = new Set([
  "t",
  "token",
  "booking_token",
  "session_token",
  "access_token",
  "refresh_token",
  "_rsc",
]);

function shouldBypass(request) {
  if (request.method !== "GET") return true;

  let url;
  try {
    url = new URL(request.url);
  } catch {
    return true;
  }
  if (url.origin !== self.location.origin) return true;

  const path = url.pathname.toLowerCase();
  if (path === "/api" || path.startsWith("/api/")) return true;
  if (path === "/cliente/sw.js") return true;
  if (path.startsWith("/checkin/")) return true;
  if (path.startsWith("/cliente/") && path.includes("/agendamento/")) {
    return true;
  }

  for (const key of url.searchParams.keys()) {
    const normalized = key.toLowerCase();
    if (TOKEN_QUERY_KEYS.has(normalized) || normalized.includes("token")) {
      return true;
    }
  }

  if (
    request.headers.get("rsc") ||
    request.headers.get("next-router-state-tree") ||
    request.headers.get("next-router-prefetch") ||
    request.headers.get("authorization")
  ) {
    return true;
  }

  return false;
}

function isCacheableStatic(url) {
  try {
    const path = new URL(url).pathname.toLowerCase();
    return CACHEABLE_PREFIXES.some((prefix) => path.startsWith(prefix));
  } catch {
    return false;
  }
}

self.addEventListener("install", (event) => {
  event.waitUntil(self.skipWaiting());
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(
        keys
          .filter(
            (key) =>
              (key.startsWith("major-cliente-") ||
                key.startsWith("major-cliente-")) &&
              key !== STATIC_CACHE,
          )
          .map((key) => caches.delete(key)),
      );
      await self.clients.claim();
    })(),
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  if (shouldBypass(request)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      (async () => {
        try {
          return await fetch(request);
        } catch {
          return new Response(
            '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Major Studio</title></head><body><main style="font-family:sans-serif;padding:24px;text-align:center"><h1>Sem conexão</h1><p>Verifique sua internet e tente novamente.</p></main></body></html>',
            {
              status: 503,
              headers: { "Content-Type": "text/html; charset=utf-8" },
            },
          );
        }
      })(),
    );
    return;
  }

  if (!isCacheableStatic(request.url)) return;

  event.respondWith(
    (async () => {
      const cache = await caches.open(STATIC_CACHE);
      // Network-first para assets estáticos: evita servir JS antigo em updates
      // do PWA; o cache fica apenas como fallback offline.
      try {
        const response = await fetch(request);
        if (
          response &&
          response.ok &&
          response.status === 200 &&
          response.type === "basic"
        ) {
          await cache.put(request, response.clone());
        }
        return response;
      } catch {
        const cached = await cache.match(request);
        if (cached) return cached;
        return new Response("", { status: 504, statusText: "Offline" });
      }
    })(),
  );
});
