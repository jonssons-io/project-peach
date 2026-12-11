import type { useClerk } from '@clerk/react'
import type { QueryClient } from '@tanstack/react-query'
import {
  createRootRouteWithContext,
  Outlet,
  redirect
} from '@tanstack/react-router'

export interface RouterContext {
  queryClient: QueryClient
  /**
   * The loaded Clerk instance. Its getters (`isSignedIn`, `session`) are live,
   * so route guards read the current sign-in state, not a render snapshot.
   * Not loaded while `offline`.
   */
  clerk: ReturnType<typeof useClerk>
  /**
   * True when the app started with no signal and Clerk hasn't loaded (#106).
   * Only the shopping list works then, from the lists saved on the phone.
   */
  offline: boolean
}

export const Route = createRootRouteWithContext<RouterContext>()({
  beforeLoad: ({ context, location }) => {
    if (context.offline && location.pathname !== '/shopping') {
      throw redirect({
        to: '/shopping'
      })
    }
  },
  component: Outlet
})
