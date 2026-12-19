import { useAuth } from '@clerk/react'
import { onlineManager, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { usePendingChanges, useShown } from '@/api/change-queue'
import { shoppingChanges, shoppingListsQueryOptions } from './api'
import { LiveShopping } from './live'

/** How often the lists are read while there is no live push connection. */
export const LIVE_REFRESH_MS = 10_000

/**
 * The household's shopping lists as the shopper sees them: the server's
 * lists with the queued changes applied (src/api/change-queue.ts), how many
 * queued changes are still waiting to be sent, and whether the phone is
 * offline.
 *
 * While the hook is mounted it keeps the lists in step with the other
 * phones. The push connection (#238) runs while someone is signed in and
 * the phone is online; the lists are read again when it opens, when it says
 * they changed, when the tab comes back and when the signal returns, but
 * not while queued changes wait (the queue reads them once it is empty).
 * While no frame arrived in the last 60 s the lists are read every 10 s.
 *
 * `query` is the lists' query, for loading, errors and retry. `lists` is
 * empty until the first read.
 */
export function useShoppingLists() {
  const online = useOnline()
  const live = useLiveConnection(online)
  const query = useQuery({
    ...shoppingListsQueryOptions(),
    // The backend answers ETag and 304 while nothing changed.
    refetchInterval: live ? false : LIVE_REFRESH_MS
  })
  const lists = useShown(shoppingChanges, query.data ?? [])
  const queued = usePendingChanges(shoppingChanges).length
  return {
    query,
    lists,
    queued,
    offline: !online
  }
}

function useOnline(): boolean {
  return useSyncExternalStore(
    (onChange) => onlineManager.subscribe(onChange),
    () => onlineManager.isOnline()
  )
}

/** Runs the push connection; true while a frame arrived in the last 60 s. */
function useLiveConnection(online: boolean): boolean {
  const { isSignedIn } = useAuth()
  const queryClient = useQueryClient()
  const [live, setLive] = useState(false)
  const enabled = Boolean(isSignedIn) && online

  useEffect(() => {
    if (!enabled) return
    // Changes still waiting to be sent: the drain reads the lists once after,
    // and a read now would only show the server's older state.
    const refresh = () => {
      if (!shoppingChanges.isIdle(queryClient)) return
      void queryClient.invalidateQueries({
        queryKey: shoppingListsQueryOptions().queryKey
      })
    }
    const connection = new LiveShopping({
      onSignal: refresh,
      onLive: setLive
    })
    connection.start()
    const onVisible = () => {
      if (document.visibilityState !== 'visible') return
      connection.check()
      refresh()
    }
    document.addEventListener('visibilitychange', onVisible)
    window.addEventListener('online', refresh)
    return () => {
      document.removeEventListener('visibilitychange', onVisible)
      window.removeEventListener('online', refresh)
      connection.stop()
    }
  }, [
    enabled,
    queryClient
  ])

  return enabled && live
}
