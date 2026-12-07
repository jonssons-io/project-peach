import { ClerkProvider } from '@clerk/react'
import { QueryClientProvider } from '@tanstack/react-query'
import { RouterProvider } from '@tanstack/react-router'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { configureApiClient } from './api/client-config'
import { registerServiceWorker } from './features/push/push'
import { getRouter } from './router'

configureApiClient()
registerServiceWorker()

const router = getRouter()
const { queryClient } = router.options.context

const clerkPublishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

const app = (
  <QueryClientProvider client={queryClient}>
    <RouterProvider router={router} />
  </QueryClientProvider>
)

const rootElement = document.getElementById('root')
if (!rootElement) throw new Error('Missing #root element')

if (!clerkPublishableKey) {
  // Sign-in arrives in #41. Until then the app still runs without a key, so
  // the walking skeleton can be checked before Clerk is set up.
  console.warn('VITE_CLERK_PUBLISHABLE_KEY is not set; Clerk is disabled.')
}

createRoot(rootElement).render(
  <StrictMode>
    {clerkPublishableKey ? (
      <ClerkProvider publishableKey={clerkPublishableKey}>{app}</ClerkProvider>
    ) : (
      app
    )}
  </StrictMode>
)
