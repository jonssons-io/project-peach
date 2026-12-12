import type { QueryClient } from '@tanstack/react-query'
import { clearOfflineData } from '@/features/offline/offline-session'
import { leavingAllBut, type Membership } from './household-choice'

/** The parts of a Clerk organization this needs. */
type ClerkOrganization = {
  id: string
  name: string
  membersCount: number
  reload: () => Promise<unknown>
  destroy: () => Promise<void>
}

/** The parts of Clerk's user this needs. */
export type ClerkUser = {
  getOrganizationMemberships: (params?: { pageSize?: number }) => Promise<{
    data: {
      organization: ClerkOrganization
      createdAt: Date
    }[]
  }>
  leaveOrganization: (organizationId: string) => Promise<unknown>
}

export type SetActive = (params: { organization: string }) => Promise<void>

/** The user's households as Clerk has them now, not as last listed. */
export async function freshMemberships(user: ClerkUser) {
  const { data } = await user.getOrganizationMemberships({
    pageSize: 20
  })
  return data
}

export function toMembership(m: {
  organization: ClerkOrganization
  createdAt: Date
}): Membership {
  return {
    id: m.organization.id,
    name: m.organization.name,
    membersCount: m.organization.membersCount,
    joinedAt: m.createdAt
  }
}

/**
 * Moves the user into `householdId`, which they're already a member of
 * (#148): makes it active, forgets everything cached from the old one, leaves
 * their other households that have other members, and deletes the ones they
 * were alone in. The backend deletes a deleted household's data when Clerk
 * tells it (#147). Safe to run again after a failure halfway.
 */
export async function switchHousehold({
  user,
  setActive,
  queryClient,
  householdId
}: {
  user: ClerkUser
  setActive: SetActive
  queryClient: QueryClient
  householdId: string
}): Promise<void> {
  const memberships = await freshMemberships(user)
  const leaving = leavingAllBut(memberships.map(toMembership), householdId)

  await setActive({
    organization: householdId
  })
  // Nothing from the old household may show in the new one.
  clearOfflineData(queryClient)

  for (const old of leaving.left) {
    await user.leaveOrganization(old.id)
  }
  for (const old of leaving.deleted) {
    const organization = memberships.find(
      (m) => m.organization.id === old.id
    )?.organization
    if (!organization) continue
    // Never delete a household someone else has joined meanwhile.
    await organization.reload()
    if (organization.membersCount > 1) {
      await user.leaveOrganization(old.id)
    } else {
      await organization.destroy()
    }
  }
}
