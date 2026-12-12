import { SignUp } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'
import { validateRedirectSearch } from '@/features/auth/redirect'

export const Route = createFileRoute('/sign-up')({
  validateSearch: validateRedirectSearch,
  component: SignUpPage
})

/**
 * Clerk's sign-up, with Google only. A join link opened by someone without
 * an account comes here with `redirect`, and goes back to the link (#148).
 */
function SignUpPage() {
  const { redirect } = Route.useSearch()
  const back = redirect ? `?redirect=${encodeURIComponent(redirect)}` : ''
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-4">
      <h1 className="font-semibold text-2xl">Foodie</h1>
      <SignUp
        routing="hash"
        signInUrl={`/sign-in${back}`}
        fallbackRedirectUrl="/"
        forceRedirectUrl={redirect}
        signInForceRedirectUrl={redirect}
      />
    </main>
  )
}
