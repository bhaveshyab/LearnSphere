/* LearnSphere service worker: app-shell cache + offline fallback for the shell.
   Lesson content is cached in IndexedDB by the app (src/offline.ts). */
const CACHE = 'learnsphere-shell-v2'
const SHELL = ['/', '/index.html', '/icon.svg', '/manifest.webmanifest']

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).catch(() => undefined))
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
  )
  self.clients.claim()
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin) return
  // Never cache API responses here. The app keeps its own offline copy of real lesson data.
  if (url.pathname.startsWith('/api/')) return
  if (req.mode === 'navigate') {
    event.respondWith(
      fetch(req)
        .then((res) => {
          const copy = res.clone()
          caches.open(CACHE).then((cache) => cache.put('/index.html', copy)).catch(() => undefined)
          return res
        })
        .catch(() => caches.match('/index.html').then((hit) => hit || new Response(
          '<!doctype html><meta charset="utf-8"><title>LearnSphere offline</title><body style="font-family:Nunito,sans-serif;background:#F5EFE6;color:#3E2B22;padding:2rem"><h1>LearnSphere is offline</h1><p>Open the app once while online, then your downloaded lessons stay available offline.</p></body>',
          { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
        )))
    )
    return
  }
  event.respondWith(
    caches.match(req).then((hit) => {
      if (hit) return hit
      return fetch(req).then((res) => {
        if (res.ok && (url.pathname.startsWith('/assets/') || url.pathname.startsWith('/icon'))) {
          const copy = res.clone()
          caches.open(CACHE).then((cache) => cache.put(req, copy)).catch(() => undefined)
        }
        return res
      })
    })
  )
})
