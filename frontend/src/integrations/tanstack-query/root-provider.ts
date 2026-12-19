import { MutationCache, QueryClient } from '@tanstack/react-query'
import { retryNetworkFailure } from '@/api/retry'
import { markStale } from '@/api/stale'
import { PLAN_EDIT_KEY, planEditOptions } from '@/features/plan/edits'
import { afterChangeAnswer } from '@/features/plan/unused-bought'

/**
 * The app's QueryClient. Here, whichever hook made a change, and also when
 * the offline queue sends it after a reload:
 * - a change that answers with `unusedBought` shows the warning and re-reads
 *   the shopping lists (#310);
 * - a change that names its kind in `meta.change` marks what that kind makes
 *   stale, answered or not (#326, src/api/stale.ts).
 * Plan edits have their defaults here, so one saved offline is sent after a
 * reload (#326).
 */
export function createQueryClient(): QueryClient {
  const queryClient: QueryClient = new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: retryNetworkFailure
      }
    },
    mutationCache: new MutationCache({
      onSuccess: (answer) => afterChangeAnswer(queryClient, answer),
      onSettled: (_answer, _error, _variables, _context, mutation) => {
        const change = mutation.meta?.change
        return change ? markStale(queryClient, change) : undefined
      }
    })
  })
  queryClient.setMutationDefaults(PLAN_EDIT_KEY, planEditOptions(queryClient))
  return queryClient
}

export function getContext() {
  return {
    queryClient: createQueryClient()
  }
}
