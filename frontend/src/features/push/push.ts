import type { PushSubscription as ApiPushSubscription } from '@/api/generated/types.gen'

/** The VAPID public key the backend signs pushes with. Not a secret. */
export const VAPID_PUBLIC_KEY = import.meta.env.VITE_VAPID_PUBLIC_KEY ?? ''

/**
 * - `supported`: this browser can subscribe to push now.
 * - `needs-install`: an iPhone/iPad outside the Home Screen app. iOS only
 *   offers web push to apps added to the Home Screen.
 * - `unsupported`: no service worker or Push API at all.
 */
export type PushSupport = 'supported' | 'needs-install' | 'unsupported'

export function isIos(nav: Navigator = navigator): boolean {
  return (
    /iPad|iPhone|iPod/.test(nav.userAgent) ||
    // iPadOS reports itself as a Mac, but Macs have no touch screen.
    (nav.userAgent.includes('Macintosh') && nav.maxTouchPoints > 1)
  )
}

export function isStandalone(win: Window = window): boolean {
  return (
    win.matchMedia?.('(display-mode: standalone)').matches === true ||
    (
      win.navigator as Navigator & {
        standalone?: boolean
      }
    ).standalone === true
  )
}

export function getPushSupport(win: Window = window): PushSupport {
  const canPush =
    'serviceWorker' in win.navigator &&
    'PushManager' in win &&
    'Notification' in win
  if (isIos(win.navigator) && !isStandalone(win)) return 'needs-install'
  return canPush ? 'supported' : 'unsupported'
}

/** Registers the service worker that shows pushes. Safe to call when unsupported. */
export function registerServiceWorker(): void {
  if (!('serviceWorker' in navigator)) return
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch((error: unknown) => {
      console.error('Service worker registration failed', error)
    })
  })
}

/** Turns a base64url VAPID key into the bytes `pushManager.subscribe` wants. */
export function urlBase64ToUint8Array(
  base64Url: string
): Uint8Array<ArrayBuffer> {
  const padding = '='.repeat((4 - (base64Url.length % 4)) % 4)
  const base64 = (base64Url + padding).replace(/-/g, '+').replace(/_/g, '/')
  const raw = atob(base64)
  const bytes = new Uint8Array(raw.length)
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i)
  return bytes
}

/** Converts the browser's subscription to the body the backend expects. */
export function toApiSubscription(
  json: PushSubscriptionJSON
): ApiPushSubscription {
  const { endpoint, keys, expirationTime } = json
  if (!endpoint || !keys?.p256dh || !keys.auth) {
    throw new Error('The browser returned an incomplete push subscription.')
  }
  return {
    endpoint,
    expirationTime: expirationTime ?? null,
    keys: {
      p256dh: keys.p256dh,
      auth: keys.auth
    }
  }
}

export class PermissionDeniedError extends Error {
  constructor() {
    super('Notifications are blocked for this site.')
    this.name = 'PermissionDeniedError'
  }
}

/**
 * Asks for notification permission and returns this device's push
 * subscription, reusing an existing one. Must run from a user gesture: iOS
 * only shows the permission prompt after a tap.
 */
export async function subscribeToPush(
  vapidPublicKey: string
): Promise<ApiPushSubscription> {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted') throw new PermissionDeniedError()

  const registration = await navigator.serviceWorker.ready
  const subscription =
    (await registration.pushManager.getSubscription()) ??
    (await registration.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: urlBase64ToUint8Array(vapidPublicKey)
    }))
  return toApiSubscription(subscription.toJSON())
}

/**
 * Whether notifications are on for this device: permission is granted and the
 * browser holds a push subscription. Reads only; never asks for permission.
 */
export async function hasDeviceSubscription(): Promise<boolean> {
  if (
    !('serviceWorker' in navigator) ||
    !('Notification' in window) ||
    Notification.permission !== 'granted'
  ) {
    return false
  }
  const registration = await navigator.serviceWorker.ready
  return (await registration.pushManager.getSubscription()) !== null
}
