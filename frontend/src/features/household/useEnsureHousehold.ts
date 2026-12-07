import {
  useAuth,
  useOrganizationCreationDefaults,
  useOrganizationList,
  useUser
} from '@clerk/react'
import { useEffect, useRef, useState } from 'react'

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
 * Makes sure the signed-in user has an active household (a Clerk
 * organization). If they already belong to one, it's made active. If they
 * belong to none, which is the case on first sign-in, one is created and made
 * active. Someone who joined through an invite already belongs to the
 * inviter's household, so no new one is created for them.
 */
export function useEnsureHousehold(): HouseholdState {
  const { orgId } = useAuth()
  const { user } = useUser()
  const { isLoaded, userMemberships, createOrganization, setActive } =
    useOrganizationList({
      userMemberships: true
    })
  const [failed, setFailed] = useState(false)
  const started = useRef(false)

  const memberships = userMemberships.data
  const membershipsLoaded = isLoaded && !userMemberships.isLoading
  const needsNewHousehold =
    !orgId && membershipsLoaded && memberships?.length === 0
  const defaults = useOrganizationCreationDefaults({
    enabled: needsNewHousehold
  })
  const defaultsSettled = !needsNewHousehold || !defaults.isLoading
  const name = householdName(defaults.data?.form.name, user?.lastName)

  useEffect(() => {
    if (
      orgId ||
      !membershipsLoaded ||
      !memberships ||
      !defaultsSettled ||
      started.current
    ) {
      return
    }
    started.current = true

    const activate = async () => {
      const existing = memberships[0]?.organization
      const organization =
        existing ??
        (await createOrganization({
          name
        }))
      await setActive({
        organization: organization.id
      })
    }

    activate().catch((error: unknown) => {
      console.error('Could not set up the household', error)
      started.current = false
      setFailed(true)
    })
  }, [
    orgId,
    membershipsLoaded,
    memberships,
    defaultsSettled,
    name,
    createOrganization,
    setActive
  ])

  if (orgId) return 'ready'
  return failed ? 'error' : 'pending'
}
