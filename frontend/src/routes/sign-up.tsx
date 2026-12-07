import { SignUp } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'

export const Route = createFileRoute('/sign-up')({
  component: SignUpPage
})

/**
 * Clerk's sign-up, for someone who opens an invite link without a Clerk
 * account yet. Clerk reads the invite ticket and adds them to the household.
 */
function SignUpPage() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-4">
      <h1 className="font-semibold text-2xl">Foodie</h1>
      <SignUp
        routing="hash"
        signInUrl="/sign-in"
        fallbackRedirectUrl="/"
      />
    </main>
  )
}
