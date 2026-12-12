import { useAuth } from '@clerk/react'
import {
  createFileRoute,
  Navigate,
  Outlet,
  redirect
} from '@tanstack/react-router'
import { TopBar } from '@/components/layout/TopBar'
import { Button } from '@/components/ui/button'
import { JoinHouseholdDialog } from '@/features/household/JoinHouseholdDialog'
import {
  type HouseholdState,
  useEnsureHousehold
} from '@/features/household/useEnsureHousehold'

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
  const { state, prompt } = useEnsureHousehold()

  return (
    <>
      <HouseholdContent state={state} />
      {prompt ? (
        <JoinHouseholdDialog
          title={`Byta till ${prompt.household.name}?`}
          intro={`Du är med i hushållet ${prompt.household.name}.`}
          leaving={prompt.leaving}
          confirmLabel={`Byt till ${prompt.household.name}`}
          declineLabel={`Lämna ${prompt.household.name}`}
          pendingDeclineLabel="Lämnar…"
          busy={prompt.busy}
          error={prompt.failed ? 'Något gick fel. Försök igen.' : undefined}
          onConfirm={prompt.confirm}
          onDecline={prompt.decline}
          onClose={prompt.askLater}
        />
      ) : null}
    </>
  )
}

function HouseholdContent({ state }: { state: HouseholdState }) {
  if (state === 'ready') return <Outlet />

  if (state === 'error') {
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
