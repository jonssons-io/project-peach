import {
  useAuth,
  useOrganizationCreationDefaults,
  useOrganizationList,
  useUser
} from '@clerk/react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  chooseHousehold,
  type HouseholdRef,
  type Leaving,
  type Membership
} from './household-choice'
import { switchHousehold } from './switch-household'

export type HouseholdState = 'ready' | 'pending' | 'error'

/**
 * The name for a new household. The Clerk dashboard's organization name
 * default ("<last name>'s Household") wins; this is the fallback when Clerk
 * suggests none.
 */
export function householdName(
  suggested: string | null | undefined,
  lastName: string | null | undefined
) {
  if (suggested?.trim()) return suggested
  return lastName ? `${lastName}'s Household` : 'Our Household'
}

/**
 * A question to someone who is a member of a shared household and of others,
 * e.g. when the app closed halfway through joining (#148).
 */
export type JoinedPrompt = {
  household: HouseholdRef
  leaving: Leaving
  /** Switches to the shared household and removes the others. */
  confirm: () => void
  /** Leaves the shared household again; the others stay as they are. */
  decline: () => void
  /** Closes the question without an answer; asked again on the next start. */
  askLater: () => void
  busy: 'confirm' | 'decline' | null
  failed: boolean
}

export type EnsuredHousehold = {
  state: HouseholdState
  prompt: JoinedPrompt | null
}

/**
 * Makes sure the signed-in user is in the right household (a Clerk
 * organization), using the rules in `household-choice.ts`:
 * - On first sign-in, with no household, one is created.
 * - A shared household (one with other members) is made active, not
 *   `memberships[0]`.
 * - A member of a shared household and of others is asked before the others
 *   are left or deleted.
 *
 * Joining through a link happens on the join page (`JoinPage`), which asks
 * before accepting.
 */
export function useEnsureHousehold(): EnsuredHousehold {
  const { orgId } = useAuth()
  const { user } = useUser()
  const queryClient = useQueryClient()
  const { isLoaded, userMemberships, createOrganization, setActive } =
    useOrganizationList({
      userMemberships: {
        pageSize: 20
      }
    })
  const [failed, setFailed] = useState(false)
  const [busy, setBusy] = useState<JoinedPrompt['busy']>(null)
  const [promptFailed, setPromptFailed] = useState(false)
  const [askLater, setAskLater] = useState(false)
  const started = useRef(false)

  const membershipsLoaded = isLoaded && !userMemberships.isLoading
  const memberships = useMemo<Membership[]>(
    () =>
      (userMemberships.data ?? []).map((m) => ({
        id: m.organization.id,
        name: m.organization.name,
        membersCount: m.organization.membersCount,
        joinedAt: m.createdAt
      })),
    [
      userMemberships.data
    ]
  )

  const choice = membershipsLoaded
    ? chooseHousehold({
        activeId: orgId,
        memberships,
        askLater
      })
    : null

  const needsNewHousehold = choice?.kind === 'create'
  const defaults = useOrganizationCreationDefaults({
    enabled: needsNewHousehold
  })
  const defaultsSettled = !needsNewHousehold || !defaults.isLoading
  const name = householdName(defaults.data?.form.name, user?.lastName)

  const choiceKind = choice?.kind
  const activateId = choice?.kind === 'activate' ? choice.household.id : null

  // The automatic steps: create a household, or make one active.
  useEffect(() => {
    if (
      busy ||
      !defaultsSettled ||
      started.current ||
      !createOrganization ||
      !setActive
    ) {
      return
    }
    if (choiceKind !== 'create' && choiceKind !== 'activate') return
    started.current = true

    const activate = async () => {
      const id =
        activateId ??
        (
          await createOrganization({
            name
          })
        ).id
      await setActive({
        organization: id
      })
      await userMemberships.revalidate?.()
    }

    activate()
      .then(() => {
        started.current = false
      })
      .catch((error: unknown) => {
        console.error('Could not set up the household', error)
        started.current = false
        setFailed(true)
      })
  }, [
    busy,
    choiceKind,
    activateId,
    defaultsSettled,
    name,
    createOrganization,
    setActive,
    userMemberships
  ])

  let prompt: JoinedPrompt | null = null
  if (user && setActive && choice?.kind === 'joined') {
    const { household, leaving } = choice

    const run = (step: 'confirm' | 'decline', work: () => Promise<void>) => {
      if (busy) return
      setBusy(step)
      setPromptFailed(false)
      work()
        .catch((error: unknown) => {
          console.error('Could not change household', error)
          setPromptFailed(true)
        })
        .finally(async () => {
          await userMemberships.revalidate?.().catch(() => undefined)
          setBusy(null)
        })
    }

    prompt = {
      household,
      leaving,
      busy,
      failed: promptFailed,
      askLater: () => setAskLater(true),
      confirm: () =>
        run('confirm', () =>
          switchHousehold({
            user,
            setActive,
            queryClient,
            householdId: household.id
          })
        ),
      decline: () =>
        run('decline', async () => {
          // Leave the household just joined; the old one stays as it is.
          const stay =
            memberships.find((m) => m.id === orgId && m.id !== household.id) ??
            memberships.find((m) => m.id !== household.id)
          if (stay) {
            await setActive({
              organization: stay.id
            })
          }
          await user.leaveOrganization(household.id)
        })
    }
  }

  // While switching, the pages are taken down, so they load afresh (from the
  // cleared cache) in the new household afterwards.
  if (orgId && choice?.kind !== 'activate' && busy !== 'confirm') {
    return {
      state: 'ready',
      prompt
    }
  }
  return {
    state: failed ? 'error' : 'pending',
    prompt
  }
}
