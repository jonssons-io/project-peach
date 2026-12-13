import { QueryClient } from '@tanstack/react-query'
import { retryNetworkFailure } from '@/api/retry'

export function getContext() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        retry: retryNetworkFailure
      }
    }
  })
  return {
    queryClient
  }
}
