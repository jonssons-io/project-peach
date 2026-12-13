import { SignIn } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'
import {
  StartScreen,
  StartScreenLoading
} from '@/components/layout/StartScreen'
import { validateRedirectSearch } from '@/features/auth/redirect'
import { useIsSsoCallback } from '@/features/auth/sso-callback'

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
  const callback = useIsSsoCallback()
  return (
    <StartScreen>
      {callback ? (
        <StartScreenLoading label="Loggar in…" />
      ) : redirect === '/join' ? (
        <p className="text-muted-foreground">
          Logga in för att gå med i hushållet.
        </p>
      ) : null}
      {/* Kept mounted while hidden: it's what finishes the sign-in. */}
      <div hidden={callback}>
        <SignIn
          routing="hash"
          signUpUrl={`/sign-up${back}`}
          fallbackRedirectUrl="/"
          forceRedirectUrl={redirect}
          signUpForceRedirectUrl={redirect}
        />
      </div>
    </StartScreen>
  )
}
