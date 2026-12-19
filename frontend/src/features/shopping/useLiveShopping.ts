import { useAuth } from '@clerk/react'
import { onlineManager, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { shoppingChanges, shoppingListsQueryOptions } from './api'
import { LiveShopping } from './live'

/**
 * Keeps the shopping lists in step through the push connection (#238) while
 * the page is open, the phone is online and someone is signed in. Returns
 * true while a frame arrived in the last 60 s: the 10 s polling rests then.
 */
export function useLiveShopping(): boolean {
  const { isSignedIn } = useAuth()
  const online = useSyncExternalStore(
    (onChange) => onlineManager.subscribe(onChange),
    () => onlineManager.isOnline()
  )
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
