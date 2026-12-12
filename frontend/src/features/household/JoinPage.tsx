import { useAuth, useOrganizationList, useUser } from '@clerk/react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import type { ReactNode } from 'react'
import { problemStatus } from '@/api/problem'
import { Button } from '@/components/ui/button'
import { leavingAllBut, type Membership } from './household-choice'
import { JoinHouseholdDialog } from './JoinHouseholdDialog'
import { acceptJoinLink, joinLinkPreviewQueryOptions } from './join-links-api'
import { switchHousehold } from './switch-household'

/**
 * Where a join link lands (#148): `/join/<token>`, signed in. Asks before
 * joining the link's household, since a household the user is alone in is
 * deleted. Declining, or closing the question, changes nothing.
 *
 * It sits outside the household gate, so someone brand new isn't given an
 * empty household first; declining sends them to the app, which makes one.
 */
export function JoinPage({ token }: { token: string }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { orgId } = useAuth()
  const { user } = useUser()
  const { isLoaded, userMemberships, setActive } = useOrganizationList({
    userMemberships: {
      pageSize: 20
    }
  })
  const preview = useQuery(joinLinkPreviewQueryOptions(token))

  const goHome = () =>
    navigate({
      to: '/'
    })

  const join = useMutation({
    mutationFn: async () => {
      if (!user || !setActive) throw new Error('Clerk is not ready')
      const joined = await acceptJoinLink(token)
      await switchHousehold({
        user,
        setActive,
        queryClient,
        householdId: joined.organizationId
      })
      // The app reads the memberships too; it mustn't see the old ones.
      await userMemberships.revalidate?.()
    },
    onSuccess: goHome
  })

  const linkGone = preview.data === null || problemStatus(join.error) === 404

  if (linkGone) {
    return (
      <JoinLayout>
        <h2 className="font-semibold text-lg">Länken fungerar inte längre</h2>
        <p className="text-muted-foreground">
          En länk gäller i 7 dagar och kan bara användas en gång. Be den som
          bjöd in dig om en ny.
        </p>
        <Button onClick={goHome}>Till Foodie</Button>
      </JoinLayout>
    )
  }

  if (preview.isError) {
    return (
      <JoinLayout>
        <p role="alert">Det gick inte att läsa länken.</p>
        <Button onClick={() => preview.refetch()}>Försök igen</Button>
      </JoinLayout>
    )
  }

  if (!preview.data || !isLoaded || userMemberships.isLoading) {
    return (
      <JoinLayout>
        <p className="text-muted-foreground">Läser inbjudan…</p>
      </JoinLayout>
    )
  }

  const household = preview.data
  const memberships: Membership[] = (userMemberships.data ?? []).map((m) => ({
    id: m.organization.id,
    name: m.organization.name,
    membersCount: m.organization.membersCount,
    joinedAt: m.createdAt
  }))

  if (memberships.some((m) => m.id === household.organizationId)) {
    return (
      <JoinLayout>
        <h2 className="font-semibold text-lg">
          Du är redan med i {household.householdName}
        </h2>
        <Button
          onClick={async () => {
            if (orgId !== household.organizationId) {
              await setActive?.({
                organization: household.organizationId
              })
            }
            await goHome()
          }}
        >
          Till Foodie
        </Button>
      </JoinLayout>
    )
  }

  return (
    <JoinLayout>
      <JoinHouseholdDialog
        title={`Gå med i ${household.householdName}?`}
        intro={`Du är inbjuden till hushållet ${household.householdName}.`}
        leaving={leavingAllBut(memberships, household.organizationId)}
        confirmLabel="Gå med"
        declineLabel="Avböj"
        pendingDeclineLabel="Avböj"
        busy={join.isPending ? 'confirm' : null}
        error={join.isError ? 'Något gick fel. Försök igen.' : undefined}
        onConfirm={() => join.mutate()}
        onDecline={goHome}
        onClose={goHome}
      />
    </JoinLayout>
  )
}

function JoinLayout({ children }: { children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-4">
      <h1 className="font-semibold text-2xl">Foodie</h1>
      <div className="grid max-w-sm justify-items-center gap-3 text-center">
        {children}
      </div>
    </main>
  )
}
