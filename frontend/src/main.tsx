import { svSE } from '@clerk/localizations'
import { ClerkProvider, useClerk } from '@clerk/react'
import { onlineManager } from '@tanstack/react-query'
import { PersistQueryClientProvider } from '@tanstack/react-query-persist-client'
import { RouterProvider } from '@tanstack/react-router'
import { StrictMode, useEffect, useRef } from 'react'
import { createRoot } from 'react-dom/client'
import { registerChangeQueues } from './api/change-queue'
import { configureApiClient } from './api/client-config'
import { enableApiMocks } from './api/mocks'
import { StartScreen } from './components/layout/StartScreen'
import {
  ConnectionFailed,
  OfflineMode,
  OfflineSessionSync,
  useStartMode
} from './features/offline/OfflineStart'
import { refreshAfterQueueDrain } from './features/plan/api'
import { registerServiceWorker } from './features/push/push'
import { shoppingChanges } from './features/shopping/api'
import { storeOrderChanges } from './features/shopping/store-order'
import { usualItemChanges } from './features/shopping/usual-api'
import { ThemeProvider } from './features/theme/theme'
import { persistOptions } from './integrations/tanstack-query/persist'
import { getRouter } from './router'
import './lib/i18n'
import './styles.css'

configureApiClient()
registerServiceWorker()

const router = getRouter()
const { queryClient } = router.options.context
// Before the cache is restored, so check-offs saved offline can be sent.
registerChangeQueues(queryClient, [
  shoppingChanges,
  usualItemChanges,
  storeOrderChanges
])
// When the signal returns the queue is sent; the stash is read again after (#277).
onlineManager.subscribe((online) => {
  if (online) void refreshAfterQueueDrain(queryClient)
})

const clerkPublishableKey = import.meta.env.VITE_CLERK_PUBLISHABLE_KEY

/**
 * Renders the router once Clerk has loaded, so route guards can trust it.
 * With no signal it renders the saved shopping list instead (#106), and
 * switches to normal once Clerk is ready.
 */
function App() {
  const clerk = useClerk()
  const mode = useStartMode(clerk)
  const wasOffline = useRef(false)

  useEffect(() => {
    if (mode === 'offline') wasOffline.current = true
    // Run the route guards again, now with Clerk.
    if (mode === 'clerk' && wasOffline.current) {
      wasOffline.current = false
      void router.invalidate()
    }
  }, [
    mode
  ])

  // The same screen sign-in and join links use, so nothing flashes.
  if (mode === 'waiting') return <StartScreen />
  if (mode === 'failed') return <ConnectionFailed />
  return (
    <>
      {mode === 'offline' ? <OfflineMode /> : <OfflineSessionSync />}
      <RouterProvider
        router={router}
        context={{
          clerk,
          offline: mode === 'offline'
        }}
      />
    </>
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
            onSuccess={() => refreshAfterQueueDrain(queryClient)}
          >
            <App />
          </PersistQueryClientProvider>
        </ClerkProvider>
      ) : (
        <MissingClerkKey />
      )}
    </ThemeProvider>
  </StrictMode>
)
