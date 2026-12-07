// @vitest-environment jsdom
import { renderHook, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { householdName, useEnsureHousehold } from './useEnsureHousehold'

const clerk = vi.hoisted(() => ({
  orgId: null as string | null,
  memberships: [] as {
    organization: {
      id: string
    }
  }[],
  suggestedName: "Jonsson's Household" as string | undefined,
  createOrganization: vi.fn(),
  setActive: vi.fn()
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({
    orgId: clerk.orgId
  }),
  useUser: () => ({
    user: {
      lastName: 'Lovelace'
    }
  }),
  useOrganizationCreationDefaults: () => ({
    isLoading: false,
    data: clerk.suggestedName
      ? {
          form: {
            name: clerk.suggestedName
          }
        }
      : null
  }),
  useOrganizationList: () => ({
    isLoaded: true,
    userMemberships: {
      data: clerk.memberships,
      isLoading: false
    },
    createOrganization: clerk.createOrganization,
    setActive: clerk.setActive
  })
}))

beforeEach(() => {
  clerk.orgId = null
  clerk.memberships = []
  clerk.suggestedName = "Jonsson's Household"
  clerk.createOrganization.mockReset().mockResolvedValue({
    id: 'org_new'
  })
  clerk.setActive.mockReset().mockResolvedValue(undefined)
})

describe('useEnsureHousehold', () => {
  it('is ready when a household is already active', () => {
    clerk.orgId = 'org_1'

    const { result } = renderHook(() => useEnsureHousehold())

    expect(result.current).toBe('ready')
    expect(clerk.createOrganization).not.toHaveBeenCalled()
    expect(clerk.setActive).not.toHaveBeenCalled()
  })

  it('creates and activates a household on first sign-in', async () => {
    const { result } = renderHook(() => useEnsureHousehold())

    expect(result.current).toBe('pending')
    await waitFor(() =>
      expect(clerk.setActive).toHaveBeenCalledWith({
        organization: 'org_new'
      })
    )
    expect(clerk.createOrganization).toHaveBeenCalledTimes(1)
    expect(clerk.createOrganization).toHaveBeenCalledWith({
      name: "Jonsson's Household"
    })
  })

  it('activates an existing household instead of creating one', async () => {
    clerk.memberships = [
      {
        organization: {
          id: 'org_invited'
        }
      }
    ]

    renderHook(() => useEnsureHousehold())

    await waitFor(() =>
      expect(clerk.setActive).toHaveBeenCalledWith({
        organization: 'org_invited'
      })
    )
    expect(clerk.createOrganization).not.toHaveBeenCalled()
  })

  it('reports an error when the household cannot be created', async () => {
    clerk.createOrganization.mockRejectedValue(new Error('nope'))
    vi.spyOn(console, 'error').mockImplementation(() => {})

    const { result } = renderHook(() => useEnsureHousehold())

    await waitFor(() => expect(result.current).toBe('error'))
  })
})

describe('householdName', () => {
  it("prefers Clerk's suggested name", () => {
    expect(householdName("Jonsson's Household", 'Lovelace')).toBe(
      "Jonsson's Household"
    )
  })

  it('falls back to the last name', () => {
    expect(householdName(undefined, 'Lovelace')).toBe("Lovelace's Household")
    expect(householdName('  ', null)).toBe('Our Household')
  })
})
