import { QueryClient } from '@tanstack/react-query'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { type ClerkUser, switchHousehold } from './switch-household'

const clearOfflineData = vi.hoisted(() => vi.fn())
vi.mock('@/features/offline/offline-session', () => ({
  clearOfflineData
}))

function organization(id: string, membersCount: number) {
  return {
    id,
    name: id,
    membersCount,
    reload: vi.fn().mockResolvedValue(undefined),
    destroy: vi.fn().mockResolvedValue(undefined)
  }
}

let calls: string[]
const setActive = vi.fn(async ({ organization }: { organization: string }) => {
  calls.push(`active ${organization}`)
})

function userWith(organizations: ReturnType<typeof organization>[]): ClerkUser {
  return {
    getOrganizationMemberships: async () => ({
      data: organizations.map((o, i) => ({
        organization: o,
        createdAt: new Date(2026, 11, i + 1)
      }))
    }),
    leaveOrganization: vi.fn(async (id: string) => {
      calls.push(`leave ${id}`)
    })
  }
}

beforeEach(() => {
  calls = []
  setActive.mockClear()
  clearOfflineData.mockClear()
})

describe('switchHousehold', () => {
  it('activates the new household, clears the cache and deletes the solo one', async () => {
    const solo = organization('org_solo', 1)
    const shared = organization('org_shared', 2)
    const user = userWith([
      solo,
      shared
    ])
    const queryClient = new QueryClient()

    await switchHousehold({
      user,
      setActive,
      queryClient,
      householdId: 'org_shared'
    })

    expect(calls[0]).toBe('active org_shared')
    expect(clearOfflineData).toHaveBeenCalledWith(queryClient)
    expect(solo.destroy).toHaveBeenCalled()
    expect(shared.destroy).not.toHaveBeenCalled()
    expect(user.leaveOrganization).not.toHaveBeenCalled()
  })

  it('leaves an old household with other members instead of deleting it', async () => {
    const other = organization('org_other', 2)
    const user = userWith([
      other,
      organization('org_shared', 2)
    ])

    await switchHousehold({
      user,
      setActive,
      queryClient: new QueryClient(),
      householdId: 'org_shared'
    })

    expect(user.leaveOrganization).toHaveBeenCalledWith('org_other')
    expect(other.destroy).not.toHaveBeenCalled()
  })

  it('only leaves a solo household that someone joined meanwhile', async () => {
    const solo = organization('org_solo', 1)
    solo.reload.mockImplementation(async () => {
      solo.membersCount = 2
    })
    const user = userWith([
      solo,
      organization('org_shared', 2)
    ])

    await switchHousehold({
      user,
      setActive,
      queryClient: new QueryClient(),
      householdId: 'org_shared'
    })

    expect(solo.destroy).not.toHaveBeenCalled()
    expect(user.leaveOrganization).toHaveBeenCalledWith('org_solo')
  })
})
