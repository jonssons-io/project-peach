import { useUser } from '@clerk/react'
import { useState } from 'react'
import { MOCK_API } from '@/api/mocks'
import { CALENDAR_SCOPES, isCalendarAccessMissing } from './api'
import { mockCalendarAccess, setMockCalendarAccess } from './mock-api'

/** Where Google sends the member back: the settings drawer, reopened. */
export function calendarReturnUrl(): string {
  return `${window.location.origin}/?settings=open`
}

/** True when the Google account has approved every scope Foodie needs. */
export function hasCalendarScopes(approvedScopes: string | undefined): boolean {
  const approved = new Set((approvedScopes ?? '').split(/\s+/))
  return CALENDAR_SCOPES.every((scope) => approved.has(scope))
}

export type CalendarAccess = {
  /** The signed-in member has granted Foodie calendar access. */
  granted: boolean
  /** Asks Google for the calendar scopes. Usually leaves the page. */
  connect: () => Promise<void>
  connecting: boolean
  /** Set when asking Google failed before leaving the page. */
  failed: boolean
}

/**
 * The access the backend sees. Clerk may still list the scopes after Google
 * has dropped them (the member revoked them), and the backend then answers
 * 422 `calendarAccessMissing`: that counts as no access, so the member is asked
 * to connect again.
 */
export function withBackendVerdict(
  access: CalendarAccess,
  ...errors: unknown[]
): CalendarAccess {
  return errors.some(isCalendarAccessMissing)
    ? {
        ...access,
        granted: false
      }
    : access
}

/**
 * The signed-in member's Google Calendar access. Sign-in only asks Google
 * for the basics, so calendar access is asked for here, when a member sets
 * up the dinner calendar: Clerk re-authorizes the member's Google account
 * with the extra scopes, and Google sends them back to the settings.
 *
 * With VITE_MOCK_API=true, granting is faked with a flag in localStorage, so
 * the flow can be tried without the Clerk dashboard setup.
 */
export function useCalendarAccess(onMockGranted?: () => void): CalendarAccess {
  const { user } = useUser()
  const [connecting, setConnecting] = useState(false)
  const [failed, setFailed] = useState(false)
  const [mockGranted, setMockGranted] = useState(mockCalendarAccess)

  const google = user?.externalAccounts.find(
    (account) => account.provider === 'google'
  )

  if (MOCK_API) {
    return {
      granted: mockGranted,
      connecting: false,
      failed: false,
      connect: async () => {
        setMockCalendarAccess(true)
        setMockGranted(true)
        onMockGranted?.()
      }
    }
  }

  return {
    granted: hasCalendarScopes(google?.approvedScopes),
    connecting,
    failed,
    connect: async () => {
      if (!google) {
        setFailed(true)
        return
      }
      setConnecting(true)
      setFailed(false)
      try {
        const account = await google.reauthorize({
          additionalScopes: [
            ...CALENDAR_SCOPES
          ],
          redirectUrl: calendarReturnUrl()
        })
        const url = account.verification?.externalVerificationRedirectURL
        if (!url) throw new Error('Clerk gave no Google URL')
        window.location.assign(url.href)
      } catch {
        setConnecting(false)
        setFailed(true)
      }
    }
  }
}
