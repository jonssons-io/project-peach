import { SignIn } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'
import { validateRedirectSearch } from '@/features/auth/redirect'

export const Route = createFileRoute('/sign-in')({
  validateSearch: validateRedirectSearch,
  component: SignInPage
})

/**
 * Clerk's sign-in. Google is the only method, set in the Clerk dashboard. A
 * join link opened while signed out comes here with `redirect`, and goes back
 * to the link after signing in (#148).
 */
function SignInPage() {
  const { redirect } = Route.useSearch()
  const back = redirect ? `?redirect=${encodeURIComponent(redirect)}` : ''
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-4">
      <h1 className="font-semibold text-2xl">Foodie</h1>
      <SignIn
        routing="hash"
        signUpUrl={`/sign-up${back}`}
        fallbackRedirectUrl="/"
        forceRedirectUrl={redirect}
        signUpForceRedirectUrl={redirect}
      />
    </main>
  )
}
