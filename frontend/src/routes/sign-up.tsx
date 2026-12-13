import { SignUp } from '@clerk/react'
import { createFileRoute } from '@tanstack/react-router'
import { useTranslation } from 'react-i18next'
import {
  StartScreen,
  StartScreenLoading
} from '@/components/layout/StartScreen'
import { validateRedirectSearch } from '@/features/auth/redirect'
import { useIsSsoCallback } from '@/features/auth/sso-callback'

export const Route = createFileRoute('/sign-up')({
  validateSearch: validateRedirectSearch,
  component: SignUpPage
})

/**
 * Clerk's sign-up, with Google only. A join link opened by someone without
 * an account comes here with `redirect`, and goes back to the link (#148).
 */
function SignUpPage() {
  const { t } = useTranslation()
  const { redirect } = Route.useSearch()
  const back = redirect ? `?redirect=${encodeURIComponent(redirect)}` : ''
  const callback = useIsSsoCallback()
  return (
    <StartScreen>
      {callback ? (
        <StartScreenLoading label={t('auth.signingIn')} />
      ) : redirect === '/join' ? (
        <p className="text-muted-foreground">{t('auth.signInToJoin')}</p>
      ) : null}
      {/* Kept mounted while hidden: it's what finishes the sign-in. */}
      <div hidden={callback}>
        <SignUp
          routing="hash"
          signInUrl={`/sign-in${back}`}
          fallbackRedirectUrl="/"
          forceRedirectUrl={redirect}
          signInForceRedirectUrl={redirect}
        />
      </div>
    </StartScreen>
  )
}
