import { SignIn } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/sign-in')({
  component: SignInPage
})

/**
 * Clerk's sign-in. Google is the only method, set in the Clerk dashboard. An
 * invite link lands here too: Clerk reads its ticket, signs the person in and
 * adds them to the household.
 */
function SignInPage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-4">
      <h1 className="font-semibold text-2xl">Foodie</h1>
      <SignIn
        routing="hash"
        signUpUrl="/sign-up"
        fallbackRedirectUrl="/"
      />
    </main>
  )
}
