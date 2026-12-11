import { svSE } from '@clerk/localizations'
import { ClerkLoaded, ClerkProvider, useClerk } from '@clerk/react'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { RouterProvider } from '@tanstack/react-router'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { configureApiClient } from './api/client-config'
import { enableApiMocks } from './api/mocks'
import { registerServiceWorker } from './features/push/push'
import { registerShoppingMutations } from './features/shopping/api'
import { ThemeProvider } from './features/theme/theme'
import { persistOptions } from './integrations/tanstack-query/persist'
import { getRouter } from './router'
import './styles.css'

configureApiClient()
registerServiceWorker()

const router = getRouter()
const { queryClient } = router.options.context
// Before the cache is restored, so check-offs saved offline can be sent.
registerShoppingMutations(queryClient)

const clerkPublishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

/** Renders the router once Clerk has loaded, so route guards can trust it. */
function App() {
  const clerk = useClerk()
  return (
    <RouterProvider
      router={router}
      context={{
        clerk
      }}
    />
  )
}

function MissingClerkKey() {
  return (
    <main className="p-6">
      <p role="alert">
        VITE_CLERK_PUBLISHABLE_KEY is not set. Add it to frontend/.env.local
        (see .env.example).
      </p>
    </main>
  )
}

const rootElement = document.getElementById('root')
if (!rootElement) throw new Error('Missing #root element')

// Mocks (VITE_MOCK_API=true) must be in place before the first request.
await enableApiMocks()

createRoot(rootElement).render(
  <StrictMode>
    <ThemeProvider>
      {clerkPublishableKey ? (
        <ClerkProvider
          publishableKey={clerkPublishableKey}
          localization={svSE}
          signInUrl="/sign-in"
          signUpUrl="/sign-up"
          afterSignOutUrl="/sign-in"
          routerPush={(to) =>
            router.navigate({
              href: to
            })
          }
          routerReplace={(to) =>
            router.navigate({
              href: to,
              replace: true
            })
          }
        >
          <PersistQueryClientProvider
            client={queryClient}
            persistOptions={persistOptions}
            onSuccess={() => queryClient.resumePausedMutations()}
          >
            <ClerkLoaded>
              <App />
            </ClerkLoaded>
          </PersistQueryClientProvider>
        </ClerkProvider>
      ) : (
        <MissingClerkKey />
      )}
    </ThemeProvider>
  </StrictMode>
)
