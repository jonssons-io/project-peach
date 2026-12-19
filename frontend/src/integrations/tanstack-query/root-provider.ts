import { MutationCache, QueryClient } from '@tanstack/react-query'
import { retryNetworkFailure } from '@/api/retry'
import { afterChangeAnswer } from '@/features/plan/unused-bought'

/**
 * The app's QueryClient. Every change that answers with `unusedBought` shows
 * the warning and re-reads the shopping lists here, whichever hook made it,
 * also when the offline queue sends it later (#310).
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
      onSuccess: (answer) => afterChangeAnswer(queryClient, answer)
    })
  })
  return queryClient
}

export function getContext() {
  return {
    queryClient: createQueryClient()
  }
}
