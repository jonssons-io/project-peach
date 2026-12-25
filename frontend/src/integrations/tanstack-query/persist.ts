import { createSyncStoragePersister } from '@tanstack/query-sync-storage-persister'
import { dehydrate, type Query, type QueryClient } from '@tanstack/react-query'
import type {
  PersistedClient,
  PersistQueryClientProviderProps
} from '@tanstack/react-query-persist-client'
import { OFFLINE_MAX_AGE_MS } from '@/features/shopping/api'

/** Where the offline cache is saved in localStorage. */
export const OFFLINE_CACHE_KEY = 'peach.offline-cache'

// Change it when the saved shapes change, so an old cache is dropped. Bumped
// for stash deduction (#277), and again for the shopping lists on the generated
// client (#286): queued changes were saved in the old shape. Bumped for plan
// edits (#326), which are now saved under one key and sent after a reload.
// Bumped for several sides (#338): a waiting plan edit held one side.
const BUSTER = 'shopping-7'

/** The queries kept on the phone, so the shopping list works offline. */
const OFFLINE_QUERIES = new Set([
  'shopping-lists',
  'store-categories',
  'usual-items'
])

const storage = typeof window === 'undefined' ? undefined : window.localStorage

const dehydrateOptions = {
  shouldDehydrateQuery: (query: Query) =>
    query.state.status === 'success' &&
    OFFLINE_QUERIES.has(String(query.queryKey[0]))
}

/**
 * Saves the shopping lists, the store categories and any check-offs not yet
 * sent in localStorage, and restores them on start (#77). Paused mutations
 * (check-offs and plan edits made offline) are saved too, and sent once the
 * cache is restored.
 */
export const persistOptions: PersistQueryClientProviderProps['persistOptions'] =
  {
    persister: createSyncStoragePersister({
      storage,
      key: OFFLINE_CACHE_KEY
    }),
    maxAge: OFFLINE_MAX_AGE_MS,
    buster: BUSTER,
    dehydrateOptions
  }

/**
 * Saves the cache at once. The persister above waits up to a second between
 * saves, so this runs before a reload to keep the latest check-offs (#106).
 */
export function saveOfflineCacheNow(queryClient: QueryClient): void {
  const persisted: PersistedClient = {
    buster: BUSTER,
    timestamp: Date.now(),
    clientState: dehydrate(queryClient, dehydrateOptions)
  }
  try {
    storage?.setItem(OFFLINE_CACHE_KEY, JSON.stringify(persisted))
  } catch {
    // A full storage keeps the last save, which the persister made.
  }
}

/** Forgets the saved cache, e.g. on sign-out. */
export function removeOfflineCache(): void {
  storage?.removeItem(OFFLINE_CACHE_KEY)
}

/** True when there's a saved cache to start from. */
export function hasOfflineCache(): boolean {
  return storage?.getItem(OFFLINE_CACHE_KEY) != null
}
