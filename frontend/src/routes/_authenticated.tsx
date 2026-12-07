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

/** Every route under this one needs a signed-in user with a household. */
export const Route = createFileRoute('/_authenticated')({
  beforeLoad: ({ context }) => {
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
