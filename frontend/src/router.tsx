import { createRouter } from '@tanstack/react-router'
import * as TanstackQuery from './integrations/tanstack-query/root-provider'
import type { RouterContext } from './routes/__root'
import { routeTree } from './routeTree.gen'

export const getRouter = () => {
  const rqContext = TanstackQuery.getContext()

  return createRouter({
    routeTree,
    context: {
      ...rqContext,
      // Set by <RouterProvider context> once Clerk has loaded (see main.tsx).
      clerk: undefined as unknown as RouterContext['clerk'],
      offline: false
    },
    defaultPreload: 'intent'
  })
}

declare module '@tanstack/react-router' {
  interface Register {
    router: ReturnType<typeof getRouter>
  }
}
