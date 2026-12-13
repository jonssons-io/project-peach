// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import { createElement, type ReactNode } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
import { householdName, useEnsureHousehold } from './useEnsureHousehold'

type MockOrganization = {
  id: string
  name: string
  membersCount: number
  reload: ReturnType<typeof vi.fn>
  destroy: ReturnType<typeof vi.fn>
}

function organization(id: string, membersCount = 1): MockOrganization {
  return {
    id,
    name: id,
    membersCount,
    reload: vi.fn().mockResolvedValue(undefined),
    destroy: vi.fn().mockResolvedValue(undefined)
  }
}

const clerk = vi.hoisted(() => ({
  orgId: null as string | null,
  memberships: [] as {
    organization: MockOrganization
    createdAt: Date
  }[],
  leaveOrganization: vi.fn(),
  createOrganization: vi.fn(),
  setActive: vi.fn()
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({
    orgId: clerk.orgId
  }),
  useUser: () => ({
    user: {
      lastName: 'Lovelace',
      leaveOrganization: clerk.leaveOrganization
    }
  }),
  useOrganizationList: () => ({
    isLoaded: true,
    userMemberships: {
      data: clerk.memberships,
      isLoading: false,
      revalidate: async () => {}
    },
    createOrganization: clerk.createOrganization,
    setActive: clerk.setActive
  })
}))

const switchHousehold = vi.hoisted(() => vi.fn().mockResolvedValue(undefined))
vi.mock('./switch-household', () => ({
  switchHousehold
}))

vi.mock('@/features/offline/offline-session', () => ({
  clearOfflineData: (queryClient: QueryClient) => queryClient.clear()
}))

const queryClient = new QueryClient()
const wrapper = ({ children }: { children: ReactNode }) =>
  createElement(
    QueryClientProvider,
    {
      client: queryClient
    },
    children
  )
const render = () =>
  renderHook(() => useEnsureHousehold(), {
    wrapper
  })

beforeEach(() => {
  clerk.orgId = null
  clerk.memberships = []
  switchHousehold.mockClear()
  clerk.leaveOrganization.mockReset().mockResolvedValue(undefined)
  clerk.createOrganization.mockReset().mockResolvedValue({
    id: 'org_new'
  })
  clerk.setActive.mockReset().mockResolvedValue(undefined)
})

describe('useEnsureHousehold', () => {
  it('is ready when a household is already active', () => {
    clerk.orgId = 'org_1'

    const { result } = render()

    expect(result.current.state).toBe('ready')
    expect(clerk.createOrganization).not.toHaveBeenCalled()
    expect(clerk.setActive).not.toHaveBeenCalled()
  })

  it('creates and activates a household on first sign-in', async () => {
    const { result } = render()

    expect(result.current.state).toBe('pending')
    await waitFor(() =>
      expect(clerk.setActive).toHaveBeenCalledWith({
        organization: 'org_new'
      })
    )
    expect(clerk.createOrganization).toHaveBeenCalledTimes(1)
    expect(clerk.createOrganization).toHaveBeenCalledWith({
      name: tk('household.name', {
        name: 'Lovelace'
      })
    })
  })

  it('activates an existing household instead of creating one', async () => {
    clerk.memberships = [
      {
        organization: organization('org_invited', 2),
        createdAt: new Date()
      }
    ]

    render()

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

    const { result } = render()

    await waitFor(() => expect(result.current.state).toBe('error'))
  })
})

describe('useEnsureHousehold: in a shared household and others (#148)', () => {
  const twoHouseholds = () => {
    clerk.orgId = 'org_solo'
    clerk.memberships = [
      {
        organization: organization('org_solo'),
        createdAt: new Date('2026-12-01')
      },
      {
        organization: organization('org_shared', 2),
        createdAt: new Date('2026-12-12')
      }
    ]
  }

  it('asks before switching, and switches on confirm', async () => {
    twoHouseholds()

    const { result } = render()

    expect(result.current.state).toBe('ready')
    expect(result.current.prompt).toMatchObject({
      household: {
        id: 'org_shared'
      },
      leaving: {
        deleted: [
          {
            id: 'org_solo'
          }
        ]
      }
    })
    expect(switchHousehold).not.toHaveBeenCalled()

    act(() => result.current.prompt?.confirm())

    await waitFor(() =>
      expect(switchHousehold).toHaveBeenCalledWith(
        expect.objectContaining({
          householdId: 'org_shared'
        })
      )
    )
  })

  it('declining leaves the shared household and keeps the old one', async () => {
    twoHouseholds()

    const { result } = render()
    act(() => result.current.prompt?.decline())

    await waitFor(() =>
      expect(clerk.leaveOrganization).toHaveBeenCalledWith('org_shared')
    )
    expect(clerk.setActive).toHaveBeenCalledWith({
      organization: 'org_solo'
    })
    expect(switchHousehold).not.toHaveBeenCalled()
  })

  it('"ask later" closes the question without changing anything', () => {
    twoHouseholds()

    const { result } = render()
    act(() => result.current.prompt?.askLater())

    expect(result.current.prompt).toBeNull()
    expect(clerk.leaveOrganization).not.toHaveBeenCalled()
    expect(switchHousehold).not.toHaveBeenCalled()
  })
})

describe('householdName', () => {
  it('uses the last name, in Swedish', () => {
    expect(householdName('Jonsson')).toBe(
      tk('household.name', {
        name: 'Jonsson'
      })
    )
    expect(householdName(' Lovelace ')).toBe(
      tk('household.name', {
        name: 'Lovelace'
      })
    )
  })

  it('adds no s after s, x or z', () => {
    expect(householdName('Lars')).toBe(
      tk('household.nameAfterS', {
        name: 'Lars'
      })
    )
    expect(householdName('Marx')).toBe(
      tk('household.nameAfterS', {
        name: 'Marx'
      })
    )
    expect(householdName('Diaz')).toBe(
      tk('household.nameAfterS', {
        name: 'Diaz'
      })
    )
  })

  it('has a name without a last name', () => {
    expect(householdName(null)).toBe(tk('household.defaultName'))
    expect(householdName('  ')).toBe(tk('household.defaultName'))
  })
})
