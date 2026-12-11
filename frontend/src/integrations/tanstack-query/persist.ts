import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister'
import type { Query } from '@tanstack/react-query'
import type { PersistQueryClientProviderProps } from '@tanstack/react-query-persist-client'
import { OFFLINE_MAX_AGE_MS } from '@/features/shopping/api'

/** The queries kept on the phone, so the shopping list works offline. */
const OFFLINE_QUERIES = new Set([
  'shopping-lists',
  'store-categories'
])

/**
 * Saves the shopping lists, the store categories and any check-offs not yet
 * sent in localStorage, and restores them on start (#77). Paused mutations
 * (check-offs made offline) are saved too, and sent once the cache is
 * restored.
 */
export const persistOptions: PersistQueryClientProviderProps['persistOptions'] =
  {
    persister: createSyncStoragePersister({
      storage: typeof window === 'undefined' ? undefined : window.localStorage,
      key: 'peach.offline-cache'
    }),
    maxAge: OFFLINE_MAX_AGE_MS,
    // Change it when the saved shapes change, so an old cache is dropped.
    buster: 'shopping-3',
    dehydrateOptions: {
      shouldDehydrateQuery: (query: Query) =>
        query.state.status === 'success' &&
        OFFLINE_QUERIES.has(String(query.queryKey[0]))
    }
  }
