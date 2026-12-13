import { createFileRoute, redirect } from '@tanstack/react-router'
import { JoinPage } from '@/features/household/JoinPage'
import { rememberJoinToken } from '@/features/household/join-token'

/**
 * A household's join link (#148): `/join#<token>`. The token is kept for this
 * tab first, so signing in with Google, which leaves the page and loses the
 * fragment, doesn't lose it.
 */
export const Route = createFileRoute('/join')({
  beforeLoad: ({ context, location }) => {
    rememberJoinToken(location.hash)
    if (!context.clerk.isSignedIn) {
      throw redirect({
        to: '/sign-in',
        search: {
          redirect: '/join'
        }
      })
    }
  },
  component: JoinPage
})
