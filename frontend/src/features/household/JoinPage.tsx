import { useAuth, useOrganizationList, useUser } from '@clerk/react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from '@tanstack/react-router'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  StartScreen,
  StartScreenCard,
  StartScreenLoading
} from '@/components/layout/StartScreen'
import { Button } from '@/components/ui/button'
import { leavingAllBut, type Membership } from './household-choice'
import { leavingText } from './JoinHouseholdDialog'
import {
  acceptJoinLink,
  isLinkGone,
  joinLinkPreviewQueryOptions
} from './join-links-api'
import {
  clearTokenFromAddress,
  forgetJoinToken,
  pendingJoinToken,
  rememberJoinToken,
  tokenFromHash
} from './join-token'
import { switchHousehold } from './switch-household'

/**
 * Where a join link lands (#148): `/join#<token>`, signed in. Asks before
 * joining the link's household, since a household the user is alone in is
 * deleted. Declining changes nothing.
 *
 * It sits outside the household gate, so someone brand new isn't given an
 * empty household first; declining sends them to the app, which makes one.
 */
export function JoinPage() {
  const [token, setToken] = useState(() => pendingJoinToken())
  // The token is kept for this tab; it needn't stay in the address bar.
  // Another link pasted into this tab only changes the fragment.
  useEffect(() => {
    clearTokenFromAddress()
    const onHashChange = () => {
      const next = tokenFromHash(window.location.hash)
      if (!next) return
      rememberJoinToken(window.location.hash)
      setToken(next)
      clearTokenFromAddress()
    }
    window.addEventListener('hashchange', onHashChange)
    return () => window.removeEventListener('hashchange', onHashChange)
  }, [])

  return (
    <JoinFlow
      key={token}
      token={token}
    />
  )
}

type Phase =
  | {
      kind: 'ask'
    }
  | {
      /** Kept until the app opens: nothing else is shown meanwhile. */
      kind: 'joining'
      householdName: string
    }
  | {
      kind: 'failed'
      gone: boolean
    }

/**
 * The question for one link. A new link starts it afresh. Every step is
 * shown under the same "Foodie" heading, so only the card or the line under
 * it changes.
 */
function JoinFlow({ token }: { token: string | null }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { orgId } = useAuth()
  const { user } = useUser()
  const { isLoaded, userMemberships, setActive } = useOrganizationList({
    userMemberships: {
      pageSize: 20
    }
  })
  const preview = useQuery({
    ...joinLinkPreviewQueryOptions(token ?? ''),
    enabled: token !== null
  })
  const [phase, setPhase] = useState<Phase>({
    kind: 'ask'
  })

  const goHome = () => {
    forgetJoinToken()
    return navigate({
      to: '/'
    })
  }

  // Not a mutation: switching households clears the whole query cache, and
  // the page must keep saying "Går med…" until the app opens. Reading the
  // preview again then would find the link used up.
  const join = async (householdName: string) => {
    if (!user || !setActive || !token) return
    setPhase({
      kind: 'joining',
      householdName
    })
    try {
      const joined = await acceptJoinLink(token)
      await switchHousehold({
        user,
        setActive,
        queryClient,
        householdId: joined.organizationId
      })
      // The app reads the memberships too; it mustn't see the old ones.
      await userMemberships.revalidate?.()
      await goHome()
    } catch (error) {
      setPhase({
        kind: 'failed',
        gone: isLinkGone(error)
      })
    }
  }

  if (phase.kind === 'joining') {
    return (
      <StartScreen>
        <StartScreenLoading
          label={t('household.joinPage.joiningHousehold', {
            name: phase.householdName
          })}
        />
      </StartScreen>
    )
  }

  const linkGone =
    token === null ||
    preview.data === null ||
    (phase.kind === 'failed' && phase.gone)

  if (linkGone) {
    return (
      <StartScreen>
        <StartScreenCard title={t('household.joinPage.linkGoneTitle')}>
          <p className="text-muted-foreground text-sm">
            {t('household.joinPage.linkGoneText')}
          </p>
          <div className="flex justify-end">
            <Button onClick={goHome}>{t('household.joinPage.toApp')}</Button>
          </div>
        </StartScreenCard>
      </StartScreen>
    )
  }

  if (preview.isError) {
    return (
      <StartScreen>
        <StartScreenCard title={t('household.joinPage.readFailedTitle')}>
          <p className="text-muted-foreground text-sm">
            {t('household.joinPage.readFailedText')}
          </p>
          <div className="flex justify-end">
            <Button onClick={() => preview.refetch()}>
              {t('common.retry')}
            </Button>
          </div>
        </StartScreenCard>
      </StartScreen>
    )
  }

  if (!preview.data || !isLoaded || userMemberships.isLoading) {
    return (
      <StartScreen>
        <StartScreenLoading label={t('household.joinPage.readingInvitation')} />
      </StartScreen>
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
      <StartScreen>
        <StartScreenCard
          title={t('household.joinPage.alreadyMemberTitle', {
            name: household.householdName
          })}
        >
          <div className="flex justify-end">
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
              {t('household.joinPage.toApp')}
            </Button>
          </div>
        </StartScreenCard>
      </StartScreen>
    )
  }

  const leaving = leavingAllBut(memberships, household.organizationId)
  return (
    <StartScreen>
      <StartScreenCard
        title={t('household.joinPage.title', {
          name: household.householdName
        })}
      >
        <p className="text-muted-foreground text-sm">
          {t('household.joinPage.invited', {
            name: household.householdName
          })}{' '}
          {leavingText(leaving)}
        </p>
        {phase.kind === 'failed' ? (
          <p
            role="alert"
            className="text-destructive text-sm"
          >
            {t('app.somethingWentWrong')}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            onClick={goHome}
          >
            {t('household.joinPage.decline')}
          </Button>
          <Button
            variant={leaving.deleted.length > 0 ? 'destructive' : 'default'}
            onClick={() => join(household.householdName)}
          >
            {t('household.joinPage.join')}
          </Button>
        </div>
      </StartScreenCard>
    </StartScreen>
  )
}
