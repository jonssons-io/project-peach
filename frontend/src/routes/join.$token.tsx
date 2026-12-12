import { createFileRoute, redirect } from '@tanstack/react-router'
import { JoinPage } from '@/features/household/JoinPage'

/**
 * A household's join link (#148). Signed out, it signs in with Google first
 * and comes back here.
 */
export const Route = createFileRoute('/join/$token')({
  beforeLoad: ({ context, location }) => {
    if (!context.clerk.isSignedIn) {
      throw redirect({
        to: '/sign-in',
        search: {
          redirect: location.pathname
        }
      })
    }
  },
  component: JoinRoute
})

function JoinRoute() {
  const { token } = Route.useParams()
  return <JoinPage token={token} />
}
