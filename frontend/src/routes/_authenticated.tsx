import { useAuth } from '@clerk/react'
import {
  createFileRoute,
  Navigate,
  Outlet,
  redirect
} from '@tanstack/react-router'
import { TopBar } from '@/components/layout/TopBar'
import { Button } from '@/components/ui/button'
import { useEnsureHousehold } from '@/features/household/useEnsureHousehold'

type AuthenticatedSearch = {
  /**
   * `open` opens the settings drawer, e.g. when Google sends a member back
   * after granting calendar access (#83).
   */
  settings?: 'open'
}

/** Every route under this one needs a signed-in user with a household. */
export const Route = createFileRoute('/_authenticated')({
  validateSearch: (search: Record<string, unknown>): AuthenticatedSearch =>
    search.settings === 'open'
      ? {
          settings: 'open'
        }
      : {},
  beforeLoad: ({ context }) => {
    // Offline from a cold start, Clerk can't tell yet (#106). The saved lists
    // are only kept for someone who was signed in, and forgotten on sign-out.
    if (context.offline) return
    if (!context.clerk.isSignedIn) {
      throw redirect({
        to: '/sign-in'
      })
    }
  },
  component: AuthenticatedLayout
})

function AuthenticatedLayout() {
  const { isSignedIn } = useAuth()
  const offline = Route.useRouteContext({
    select: (context) => context.offline
  })

  if (offline) {
    return (
      <div className="min-h-dvh">
        <TopBar offline />
        <main className="mx-auto max-w-5xl px-4 py-6">
          <Outlet />
        </main>
      </div>
    )
  }

  // The guard above runs on navigation; this catches signing out (or the
  // session ending) while already on a page.
  if (!isSignedIn) {
    return <Navigate to="/sign-in" />
  }

  return (
    <div className="min-h-dvh">
      <TopBar />
      <main className="mx-auto max-w-5xl px-4 py-6">
        <HouseholdGate />
      </main>
    </div>
  )
}

function HouseholdGate() {
  const household = useEnsureHousehold()

  if (household === 'ready') return <Outlet />

  if (household === 'error') {
    return (
      <div
        role="alert"
        className="grid justify-items-start gap-3"
      >
        <p>Det gick inte att förbereda ert hushåll.</p>
        <Button onClick={() => window.location.reload()}>Försök igen</Button>
      </div>
    )
  }

  return <p className="text-muted-foreground">Förbereder ert hushåll…</p>
}
