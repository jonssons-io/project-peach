import { onlineManager, type QueryClient } from '@tanstack/react-query'
import {
  hasOfflineCache,
  removeOfflineCache
} from '@/integrations/tanstack-query/persist'

/**
 * Opening the shopping list with no signal from a cold start (#106).
 *
 * Clerk loads from the network, so with no signal it never signs in. The app
 * then starts in an offline mode instead: it shows the Handla page from the
 * lists saved on the phone, and keeps every change queued until Clerk is
 * ready. Only someone who was signed in to a household on this phone gets
 * it: the household is saved here while signed in, and forgotten (with the
 * saved lists) on sign-out.
 */

const SESSION_KEY = 'peach.offline-session'

/** How long Clerk may load before the saved lists are shown anyway. */
export const OFFLINE_START_DELAY_MS = 3_000

/** Who the saved lists belong to. */
export type OfflineSession = {
  userId: string
  orgId: string
}

function storage(): Storage | undefined {
  return typeof window === 'undefined' ? undefined : window.localStorage
}

export function readOfflineSession(): OfflineSession | null {
  try {
    const saved = JSON.parse(storage()?.getItem(SESSION_KEY) ?? 'null')
    return typeof saved?.userId === 'string' && typeof saved?.orgId === 'string'
      ? {
          userId: saved.userId,
          orgId: saved.orgId
        }
      : null
  } catch {
    return null
  }
}

export function saveOfflineSession(session: OfflineSession): void {
  storage()?.setItem(SESSION_KEY, JSON.stringify(session))
}

/** True when there's anything household-specific saved on the phone. */
export function hasOfflineData(): boolean {
  return storage()?.getItem(SESSION_KEY) != null || hasOfflineCache()
}

/** True when the app may start offline: someone signed in saved lists here. */
export function canStartOffline(): boolean {
  return readOfflineSession() !== null && hasOfflineCache()
}

/**
 * Forgets everything household-specific: the cache in memory, the saved
 * lists and queued changes, and who they belonged to. On sign-out, and when
 * someone else signs in.
 */
export function clearOfflineData(queryClient: QueryClient): void {
  queryClient.clear()
  removeOfflineCache()
  storage()?.removeItem(SESSION_KEY)
}

/**
 * Keeps the saved household in step with Clerk, once it has loaded. Signed
 * out: everything saved is forgotten. Another user or household: the old one's
 * lists are forgotten first.
 */
export function syncOfflineSession(
  queryClient: QueryClient,
  auth: {
    isSignedIn: boolean
    userId: string | null | undefined
    orgId: string | null | undefined
  }
): void {
  if (!auth.isSignedIn) {
    if (hasOfflineData()) clearOfflineData(queryClient)
    return
  }
  // Still setting up the household.
  if (!auth.userId || !auth.orgId) return
  const saved = readOfflineSession()
  if (saved?.userId === auth.userId && saved.orgId === auth.orgId) return
  if (saved) clearOfflineData(queryClient)
  saveOfflineSession({
    userId: auth.userId,
    orgId: auth.orgId
  })
}

/** TanStack Query's own listener: online and offline events on the window. */
function windowOnlineListener(setOnline: (online: boolean) => void) {
  const online = () => setOnline(true)
  const offline = () => setOnline(false)
  window.addEventListener('online', online)
  window.addEventListener('offline', offline)
  return () => {
    window.removeEventListener('online', online)
    window.removeEventListener('offline', offline)
  }
}

/**
 * Holds every request until Clerk is ready, since none can be signed in
 * before. Changes made meanwhile are queued, not sent and lost.
 */
export function holdRequests(): void {
  onlineManager.setEventListener(() => undefined)
  onlineManager.setOnline(false)
}

/** Lets requests through again; queued changes are sent if online. */
export function releaseRequests(): void {
  onlineManager.setEventListener(windowOnlineListener)
  onlineManager.setOnline(navigator.onLine)
}
