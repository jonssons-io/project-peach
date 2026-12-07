import type { useClerk } from '@clerk/react'
import type { QueryClient } from '@tanstack/react-query'
import { createRootRouteWithContext, Outlet } from '@tanstack/react-router'

export interface RouterContext {
  queryClient: QueryClient
  /**
   * The loaded Clerk instance. Its getters (`isSignedIn`, `session`) are live,
   * so route guards read the current sign-in state, not a render snapshot.
   */
  clerk: ReturnType<typeof useClerk>
}

export const Route = createRootRouteWithContext<RouterContext>()({
  component: Outlet
})
