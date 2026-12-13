import { useAuth } from '@clerk/react'
import { type QueryClient, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Button } from '@/components/ui/button'
import { saveOfflineCacheNow } from '@/integrations/tanstack-query/persist'
import {
  canStartOffline,
  holdRequests,
  OFFLINE_START_DELAY_MS,
  releaseRequests,
  syncOfflineSession
} from './offline-session'

/**
 * - `clerk`: Clerk has loaded; the app runs as usual.
 * - `offline`: no signal, or Clerk is slow or failed, and there are saved
 *   lists: the Handla page opens from them (#106).
 * - `waiting`: Clerk is still loading; nothing is shown yet.
 * - `failed`: Clerk failed and there's nothing saved to show.
 */
export type StartMode = 'clerk' | 'offline' | 'waiting' | 'failed'

export function startMode(
  clerk: {
    loaded: boolean
    status: string
  },
  waited: boolean,
  savedLists: boolean
): StartMode {
  if (clerk.loaded) return 'clerk'
  const failed = clerk.status === 'error'
  if ((failed || waited) && savedLists) return 'offline'
  return failed ? 'failed' : 'waiting'
}

/**
 * How the app starts, from Clerk's state. With no signal it starts offline
 * at once; with a weak one, after OFFLINE_START_DELAY_MS.
 */
export function useStartMode(clerk: {
  loaded: boolean
  status: string
}): StartMode {
  const [waited, setWaited] = useState(() => !navigator.onLine)

  useEffect(() => {
    if (waited) return
    const stopWaiting = () => setWaited(true)
    const timer = window.setTimeout(stopWaiting, OFFLINE_START_DELAY_MS)
    window.addEventListener('offline', stopWaiting)
    return () => {
      window.clearTimeout(timer)
      window.removeEventListener('offline', stopWaiting)
    }
  }, [
    waited
  ])

  return startMode(clerk, waited, canStartOffline())
}

/** Saves the lists and any queued changes at once, then reloads the app. */
export function reloadApp(queryClient: QueryClient): void {
  saveOfflineCacheNow(queryClient)
  window.location.reload()
}

/**
 * While the app runs offline: holds every request, so changes stay queued,
 * and reloads once the signal returns, so Clerk can sign in and the queued
 * changes are sent. Clerk doesn't retry by itself after failing to load.
 */
export function OfflineMode() {
  const queryClient = useQueryClient()

  useEffect(() => {
    holdRequests()
    const reload = () => reloadApp(queryClient)
    window.addEventListener('online', reload)
    return () => {
      window.removeEventListener('online', reload)
      releaseRequests()
    }
  }, [
    queryClient
  ])

  return null
}

/** Once Clerk has loaded: keeps the saved household in step with sign-in. */
export function OfflineSessionSync() {
  const queryClient = useQueryClient()
  const { isLoaded, isSignedIn, userId, orgId } = useAuth()

  useEffect(() => {
    if (!isLoaded) return
    syncOfflineSession(queryClient, {
      isSignedIn: isSignedIn === true,
      userId,
      orgId
    })
  }, [
    queryClient,
    isLoaded,
    isSignedIn,
    userId,
    orgId
  ])

  return null
}

/** Clerk failed to load and nothing is saved to show. */
export function ConnectionFailed() {
  const { t } = useTranslation()
  return (
    <main className="grid justify-items-start gap-3 p-6">
      <p role="alert">{t('offline.connectionFailed')}</p>
      <Button onClick={() => window.location.reload()}>
        {t('common.retry')}
      </Button>
    </main>
  )
}
