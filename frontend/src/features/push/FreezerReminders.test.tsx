// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { client } from '@/api/generated/client.gen'
import { tk } from '@/test/tk'
import { FreezerReminders } from './FreezerReminders'

function renderWithClient(ui: React.ReactNode) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false
      },
      mutations: {
        retry: false
      }
    }
  })
  return render(
    <QueryClientProvider client={queryClient}>{ui}</QueryClientProvider>
  )
}

function fakeServer(initial: boolean, putStatus = 200) {
  let enabled = initial
  const saved: unknown[] = []
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const request = new Request(input as RequestInfo, init)
    if (request.method === 'PUT') {
      if (putStatus !== 200)
        return new Response('{}', {
          status: putStatus
        })
      const body = (await request.json()) as {
        enabled: boolean
      }
      saved.push(body)
      enabled = body.enabled
    }
    return Response.json({
      enabled
    })
  })
  client.setConfig({
    baseUrl: 'https://api.test',
    fetch: fetchMock
  })
  return {
    fetchMock,
    saved
  }
}

afterEach(() => {
  cleanup()
})

describe('FreezerReminders', () => {
  it('shows the saved choice and that it is one a month', async () => {
    fakeServer(true)
    renderWithClient(<FreezerReminders />)
    const toggle = await screen.findByRole('switch', {
      name: tk('push.freezer.label')
    })
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )
    expect(screen.getByText(tk('push.freezer.description'))).toBeTruthy()
  })

  it('turns the reminders off for the member with a PUT', async () => {
    const { saved } = fakeServer(true)
    renderWithClient(<FreezerReminders />)
    const toggle = await screen.findByRole('switch')
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )

    fireEvent.click(toggle)

    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('false')
    )
    await vi.waitFor(() => expect(saved.length).toBe(1))
    expect(saved).toEqual([
      {
        enabled: false
      }
    ])
  })

  it('puts the switch back and says so when saving fails', async () => {
    fakeServer(true, 500)
    renderWithClient(<FreezerReminders />)
    const toggle = await screen.findByRole('switch')
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )

    fireEvent.click(toggle)

    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('push.freezer.saveFailed')
    )
    expect(toggle.getAttribute('aria-checked')).toBe('true')
  })

  it('says so, and cannot be switched, when the choice cannot be read', async () => {
    // As before the backend has the operation, too.
    client.setConfig({
      baseUrl: 'https://api.test',
      fetch: async () =>
        Response.json(
          {
            detail: 'Not Found'
          },
          {
            status: 404
          }
        )
    })
    renderWithClient(<FreezerReminders />)
    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('push.freezer.loadFailed')
    )
    expect(screen.getByRole('switch').hasAttribute('disabled')).toBe(true)
  })

  it('says that a save without signal was not saved', async () => {
    const { fetchMock } = fakeServer(true)
    renderWithClient(<FreezerReminders />)
    const toggle = await screen.findByRole('switch')
    await vi.waitFor(() =>
      expect(toggle.getAttribute('aria-checked')).toBe('true')
    )
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'))

    fireEvent.click(toggle)

    expect((await screen.findByRole('alert')).textContent).toBe(
      tk('offline.notSaved')
    )
    expect(toggle.getAttribute('aria-checked')).toBe('true')
  })
})
