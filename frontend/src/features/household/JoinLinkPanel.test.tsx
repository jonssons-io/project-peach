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
import { expiresText, JoinLinkPanel } from './MembersDrawer'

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
    queryFn: async () => api.link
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

function renderPanel() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      }
    }
  })
  render(
    <QueryClientProvider client={queryClient}>
      <JoinLinkPanel />
    </QueryClientProvider>
  )
}

afterEach(() => {
  cleanup()
  api.link = null
})

describe('JoinLinkPanel', () => {
  it('makes a link and shows it, then turns it off', async () => {
    renderPanel()

    fireEvent.click(
      await screen.findByRole('button', {
        name: 'Skapa länk'
      })
    )

    const field = await screen.findByLabelText('Inbjudningslänk')
    expect((field as HTMLInputElement).value).toBe(
      `${window.location.origin}/join/tok123`
    )

    fireEvent.click(
      screen.getByRole('button', {
        name: 'Ta bort länken'
      })
    )
    await waitFor(() =>
      expect(screen.queryByLabelText('Inbjudningslänk')).toBeNull()
    )
  })
})

describe('JoinLinkPanel: copying', () => {
  it('shows a check mark, then the copy icon again', async () => {
    api.link = {
      token: 'tok123',
      expiresAt: '2026-12-19T12:00:00Z'
    }
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.assign(navigator, {
      clipboard: {
        writeText
      }
    })
    renderPanel()
    const copy = await screen.findByRole('button', {
      name: 'Kopiera länken'
    })

    vi.useFakeTimers()
    try {
      await act(async () => {
        fireEvent.click(copy)
      })
      expect(writeText).toHaveBeenCalledWith(
        `${window.location.origin}/join/tok123`
      )
      expect(screen.getByRole('status').textContent).toBe('Länken är kopierad.')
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
      'Gäller till 19 december. Kan användas en gång.'
    )
  })
})
