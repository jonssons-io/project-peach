// Foodie service worker. For now it only shows push notifications (#39);
// there is no offline caching.

self.addEventListener('install', () => {
  self.skipWaiting()
})

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim())
})

// The backend sends JSON: { "title": "...", "body": "...", "url": "/..." }.
// Anything else is shown as plain text, so a test push always shows up.
self.addEventListener('push', (event) => {
  let payload = {}
  if (event.data) {
    try {
      payload = event.data.json()
    } catch {
      payload = { body: event.data.text() }
    }
  }
  const title = payload.title || 'Foodie'
  event.waitUntil(
    self.registration.showNotification(title, {
      body: payload.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      data: { url: payload.url || '/' }
    })
  )
})

// Tapping the notification focuses an open Foodie window, or opens one.
self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const url = new URL(event.notification.data?.url || '/', self.location.origin)
  event.waitUntil(
    self.clients
      .matchAll({ type: 'window', includeUncontrolled: true })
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
