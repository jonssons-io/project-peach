// Foodie service worker. It keeps the app shell on the phone, so the
// installed app opens with no signal (#106), and shows push notifications
// (#39).
//
// This file is a template: the build fills in the two values below (see
// vite-plugin.ts). In dev both are empty and nothing is cached.

/** Every file of the built app: index.html, the assets, the icons. */
const PRECACHE = self.__FOODIE_PRECACHE__
/** Changes with every build, so a new app replaces the old cache. */
const VERSION = self.__FOODIE_VERSION__

const CACHE_PREFIX = 'foodie-shell-'
const CACHE = `${CACHE_PREFIX}${VERSION}`
const INDEX = '/index.html'
/** How long a page load may wait for the network before using the cache. */
const NAVIGATION_TIMEOUT_MS = 3000

self.addEventListener('install', (event) => {
  self.skipWaiting()
  if (!PRECACHE) return
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      cache.addAll(
        PRECACHE.map(
          (url) =>
            new Request(url, {
              cache: 'reload'
            })
        )
      )
    )
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith(CACHE_PREFIX) && key !== CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  )
})

self.addEventListener('fetch', (event) => {
  if (!PRECACHE) return
  const { request } = event
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  // The API, Clerk and other sites go straight to the network.
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) {
    return
  }
  event.respondWith(
    request.mode === 'navigate' ? openPage(request) : cachedFile(request)
  )
})

/**
 * A page load: the network first, so a new version shows at once. With no
 * signal, or a weak one, the cached app instead; it then reads the lists
 * saved on the phone.
 */
async function openPage(request) {
  const cached = await caches.match(INDEX, {
    cacheName: CACHE
  })
  const network = fetch(request)
  if (!cached) return network
  const timeout = new Promise((resolve) => {
    setTimeout(() => resolve(cached), NAVIGATION_TIMEOUT_MS)
  })
  return Promise.race([
    network.catch(() => cached),
    timeout
  ])
}

/** The built files never change under the same name, so the cache wins. */
async function cachedFile(request) {
  const cached = await caches.match(request, {
    cacheName: CACHE
  })
  return cached ?? fetch(request)
}

// The backend sends JSON: { "title": "...", "body": "...", "url": "/..." }.
// Anything else is shown as plain text, so a test push always shows up.
self.addEventListener('push', (event) => {
  let payload = {}
  if (event.data) {
    try {
      payload = event.data.json()
    } catch {
      payload = {
        body: event.data.text()
      }
    }
  }
  const title = payload.title || 'Foodie'
  event.waitUntil(
    self.registration.showNotification(title, {
      body: payload.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      data: {
        url: payload.url || '/'
      }
    })
  )
})

// Tapping the notification focuses an open Foodie window, or opens one.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/', self.location.origin)
  event.waitUntil(
    self.clients
      .matchAll({
        type: 'window',
        includeUncontrolled: true
      })
      .then((windows) => {
        const open = windows.find((w) => new URL(w.url).origin === url.origin)
        if (open) {
          return open
            .focus()
            .then((client) => client.navigate(url.href))
            .catch(() => undefined)
        }
        return self.clients.openWindow(url.href)
      })
  )
})
