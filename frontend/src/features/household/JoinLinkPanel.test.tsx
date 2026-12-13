// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor
} from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { tk } from '@/test/tk'
import { expiresText, JoinLinkPanel } from './MembersDrawer'

// What the server holds. GET answers only `expiresAt`, like the real one.
const api = vi.hoisted(() => ({
  link: null as {
    token: string
    expiresAt: string
  } | null
}))

vi.mock('./join-links-api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('./join-links-api')>()),
  joinLinkQueryOptions: () => ({
    queryKey: [
      'household',
      'join-link'
    ],
    queryFn: async () =>
      api.link
        ? {
            expiresAt: api.link.expiresAt
          }
        : null
  }),
  createJoinLink: async () => {
    api.link = {
      token: 'tok123',
      expiresAt: '2026-12-19T12:00:00Z'
    }
    return api.link
  },
  deleteJoinLink: async () => {
    api.link = null
  }
}))

function renderPanel(
  queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
) {
  const view = render(
    <QueryClientProvider client={queryClient}>
      <JoinLinkPanel />
    </QueryClientProvider>
  )
  return {
    queryClient,
    ...view
  }
}

async function createLink() {
  fireEvent.click(
    await screen.findByRole('button', {
      name: tk('household.joinLink.create')
    })
  )
  return screen.findByLabelText(tk('household.joinLink.urlLabel'))
}

afterEach(() => {
  cleanup()
  api.link = null
})

describe('JoinLinkPanel', () => {
  it('makes a link and shows it, then turns it off', async () => {
    renderPanel()

    const field = await createLink()
    expect((field as HTMLInputElement).value).toBe(
      `${window.location.origin}/join#tok123`
    )

    fireEvent.click(
      screen.getByRole('button', {
        name: tk('household.joinLink.remove')
      })
    )
    await waitFor(() =>
      expect(
        screen.queryByLabelText(tk('household.joinLink.urlLabel'))
      ).toBeNull()
    )
  })

  it('keeps showing the link it made after a refetch', async () => {
    const { queryClient } = renderPanel()
    await createLink()

    await act(() => queryClient.invalidateQueries())

    expect(
      (
        screen.getByLabelText(
          tk('household.joinLink.urlLabel')
        ) as HTMLInputElement
      ).value
    ).toBe(`${window.location.origin}/join#tok123`)
  })

  it('says a link is out when it cannot show it', async () => {
    api.link = {
      token: 'made-elsewhere',
      expiresAt: '2026-12-19T12:00:00Z'
    }
    renderPanel()

    expect(
      await screen.findByText(
        tk('household.joinLink.exists', {
          date: '19 december'
        })
      )
    ).toBeTruthy()
    expect(
      screen.queryByLabelText(tk('household.joinLink.urlLabel'))
    ).toBeNull()

    fireEvent.click(
      screen.getByRole('button', {
        name: tk('household.joinLink.createNew')
      })
    )
    expect(
      await screen.findByLabelText(tk('household.joinLink.urlLabel'))
    ).toBeTruthy()
  })

  it('stops showing its link once the other member made a new one', async () => {
    const { queryClient } = renderPanel()
    await createLink()

    api.link = {
      token: 'theirs',
      expiresAt: '2026-12-20T09:00:00Z'
    }
    await act(() => queryClient.invalidateQueries())

    expect(
      await screen.findByText(
        tk('household.joinLink.exists', {
          date: '20 december'
        })
      )
    ).toBeTruthy()
    expect(
      screen.queryByLabelText(tk('household.joinLink.urlLabel'))
    ).toBeNull()
  })
})

describe('JoinLinkPanel: copying', () => {
  it('shows a check mark, then the copy icon again', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.assign(navigator, {
      clipboard: {
        writeText
      }
    })
    renderPanel()
    await createLink()
    const copy = await screen.findByRole('button', {
      name: tk('household.joinLink.copy')
    })

    vi.useFakeTimers()
    try {
      await act(async () => {
        fireEvent.click(copy)
      })
      expect(writeText).toHaveBeenCalledWith(
        `${window.location.origin}/join#tok123`
      )
      expect(screen.getByRole('status').textContent).toBe(
        tk('household.joinLink.copied')
      )
      expect(copy.querySelector('.lucide-check')).not.toBeNull()

      act(() => {
        vi.advanceTimersByTime(2500)
      })
      expect(copy.querySelector('.lucide-check')).toBeNull()
      expect(screen.getByRole('status').textContent).toBe('')
    } finally {
      vi.useRealTimers()
    }
  })
})

describe('expiresText', () => {
  it('says when the link stops working, in Swedish', () => {
    expect(expiresText('2026-12-19T12:00:00Z')).toBe(
      tk('household.joinLink.expires', {
        date: '19 december'
      })
    )
  })
})
