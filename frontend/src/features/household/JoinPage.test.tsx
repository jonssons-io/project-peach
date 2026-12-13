// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
import { JoinPage } from './JoinPage'

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  previewJoinLink: vi.fn(),
  acceptJoinLink: vi.fn(),
  switchHousehold: vi.fn(),
  memberships: [] as {
    organization: {
      id: string
      name: string
      membersCount: number
    }
    createdAt: Date
  }[]
}))

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => mocks.navigate
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({
    orgId: 'org_mine'
  }),
  useUser: () => ({
    user: {
      id: 'user_1'
    }
  }),
  useOrganizationList: () => ({
    isLoaded: true,
    setActive: vi.fn(),
    userMemberships: {
      isLoading: false,
      data: mocks.memberships,
      revalidate: vi.fn()
    }
  })
}))

vi.mock('./join-links-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./join-links-api')>()),
  acceptJoinLink: mocks.acceptJoinLink,
  joinLinkPreviewQueryOptions: (token: string) => ({
    queryKey: [
      'join-links',
      'preview',
      token
    ],
    queryFn: () => mocks.previewJoinLink(token),
    retry: false
  })
}))

vi.mock('./switch-household', () => ({
  switchHousehold: mocks.switchHousehold
}))

const preview = {
  organizationId: 'org_theirs',
  householdName: 'Anderssons hushåll',
  expiresAt: '2026-12-19T12:00:00Z'
}

function renderPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  render(
    <QueryClientProvider client={queryClient}>
      <JoinPage />
    </QueryClientProvider>
  )
  return queryClient
}

beforeEach(() => {
  window.history.replaceState(null, '', '/join#tok123')
  mocks.memberships = [
    {
      organization: {
        id: 'org_mine',
        name: 'Jonssons hushåll',
        membersCount: 1
      },
      createdAt: new Date('2026-12-01')
    }
  ]
  mocks.navigate.mockReset().mockResolvedValue(undefined)
  mocks.previewJoinLink.mockReset().mockResolvedValue(preview)
  mocks.acceptJoinLink.mockReset().mockResolvedValue({
    organizationId: 'org_theirs',
    householdName: 'Anderssons hushåll'
  })
  mocks.switchHousehold.mockReset()
})

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

describe('JoinPage', () => {
  it('asks first, saying what is deleted', async () => {
    renderPage()

    expect(
      await screen.findByRole('heading', {
        name: tk('household.joinPage.title', {
          name: 'Anderssons hushåll'
        })
      })
    ).toBeTruthy()
    expect(
      screen.getByText(
        tk('household.leaving.deletedOne', {
          name: 'Jonssons hushåll'
        }),
        {
          exact: false
        }
      )
    ).toBeTruthy()
    expect(mocks.previewJoinLink).toHaveBeenCalledWith('tok123')
    // The token isn't left in the address bar.
    expect(window.location.hash).toBe('')
  })

  it('keeps saying it is joining until the app opens', async () => {
    const queryClient = renderPage()
    const joining = tk('household.joinPage.joiningHousehold', {
      name: 'Anderssons hushåll'
    })
    let finishSwitch = () => {}
    mocks.switchHousehold.mockImplementation(async () => {
      // Switching clears the cache; the used link would now be 404.
      mocks.previewJoinLink.mockResolvedValue(null)
      queryClient.clear()
      await new Promise<void>((resolve) => {
        finishSwitch = resolve
      })
    })

    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('household.joinPage.join')
      })
    )

    expect(await screen.findByText(joining)).toBeTruthy()
    expect(
      screen.queryByText(tk('household.joinPage.linkGoneTitle'))
    ).toBeNull()
    expect(
      screen.queryByText(tk('household.joinPage.readingInvitation'))
    ).toBeNull()

    await act(async () => finishSwitch())
    expect(mocks.navigate).toHaveBeenCalledWith({
      to: '/'
    })
    expect(screen.getByText(joining)).toBeTruthy()
  })

  it('says so when the link was used up before joining', async () => {
    mocks.acceptJoinLink.mockRejectedValue({
      status: 404,
      detail: 'No such join link.'
    })
    renderPage()

    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('household.joinPage.join')
      })
    )

    expect(
      await screen.findByText(tk('household.joinPage.linkGoneTitle'))
    ).toBeTruthy()
    expect(mocks.switchHousehold).not.toHaveBeenCalled()
  })

  it('asks again after another error', async () => {
    mocks.acceptJoinLink.mockRejectedValue({
      status: 500
    })
    renderPage()

    fireEvent.click(
      await screen.findByRole('button', {
        name: tk('household.joinPage.join')
      })
    )

    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('app.somethingWentWrong')
    )
    expect(
      screen.getByRole('button', {
        name: tk('household.joinPage.join')
      })
    ).toBeTruthy()
  })
})
